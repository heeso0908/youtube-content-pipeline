import pytest

from src.config import SnowflakeSettings
from src.storage import snowflake_loader as sl


def make_settings(password="topsecret"):
    return SnowflakeSettings(
        account="acct",
        user="user",
        password=password,
        role="YT_PIPELINE_ROLE",
        warehouse="YT_WH",
        database="YOUTUBE_ANALYTICS",
        raw_schema="RAW",
        monitoring_schema="MONITORING",
        stage="RAW.YT_S3_STAGE",
        s3_raw_prefix="raw/youtube/video_stats",
    )


# ── Fake Snowflake connection ────────────────────────────────

class FakeCursor:
    def __init__(self, count_before=0, copy_rows=None, copy_columns=None,
                 fail_on=None, fail_message="boom"):
        self.count_before = count_before
        self.copy_rows = copy_rows if copy_rows is not None else []
        self._columns = copy_columns or []
        self.fail_on = fail_on
        self.fail_message = fail_message
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError(self.fail_message)

    def fetchone(self):
        return (self.count_before,)

    def fetchall(self):
        return self.copy_rows

    @property
    def description(self):
        return [(c,) for c in self._columns]


class FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor
        self.committed = 0
        self.rolled_back = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        pass


_COPY_COLS = ["file", "status", "rows_parsed", "rows_loaded", "error_limit", "errors_seen"]


# ── 순수 헬퍼 ────────────────────────────────────────────────

def test_parse_s3_uri_ok():
    assert sl.parse_s3_uri("s3://bucket/a/b/c.ndjson") == ("bucket", "a/b/c.ndjson")


def test_parse_s3_uri_invalid():
    with pytest.raises(ValueError):
        sl.parse_s3_uri("https://bucket/x")


def test_stage_relative_path_strips_prefix():
    key = "raw/youtube/video_stats/collected_date=2026-07-23/run_id=x/video_stats.ndjson"
    rel = sl.stage_relative_path(key, "raw/youtube/video_stats")
    assert rel == "collected_date=2026-07-23/run_id=x/video_stats.ndjson"


def test_stage_relative_path_no_prefix():
    assert sl.stage_relative_path("a/b.ndjson", "") == "a/b.ndjson"


def test_build_copy_sql_shape():
    sql = sl.build_copy_sql(make_settings(), "collected_date=2026-07-23/run_id=x/video_stats.ndjson")
    assert "COPY INTO YOUTUBE_ANALYTICS.RAW.YOUTUBE_VIDEO_STATS" in sql
    assert "$1:payload" in sql
    assert "@YOUTUBE_ANALYTICS.RAW.YT_S3_STAGE/collected_date=2026-07-23" in sql
    assert "ON_ERROR = 'ABORT_STATEMENT'" in sql
    assert "FORCE" not in sql  # 기본 FORCE 미사용


def test_parse_copy_result_sums_rows_loaded():
    rows = [("f1", "LOADED", 3, 3, 1, 0)]
    assert sl.parse_copy_result(_COPY_COLS, rows) == 3


def test_parse_copy_result_no_column_returns_zero():
    assert sl.parse_copy_result(["status", "message"], [("SKIPPED", "0 files")]) == 0


def test_reconciliation_status():
    assert sl.reconciliation_status(3, 3) == sl.RECON_MATCHED
    assert sl.reconciliation_status(5, 3) == sl.RECON_MISMATCH


def test_sanitize_error_redacts_secret_and_truncates():
    out = sl.sanitize_error("failed with password=topsecret\nline2", secrets=["topsecret"])
    assert "topsecret" not in out
    assert "***" in out
    assert "\n" not in out


# ── 오케스트레이션 (FakeConn) ────────────────────────────────

def test_copy_success_matched():
    cur = FakeCursor(count_before=0, copy_rows=[("f", "LOADED", 3, 3, 1, 0)], copy_columns=_COPY_COLS)
    conn = FakeConn(cur)
    result = sl.copy_s3_object_to_raw(
        "s3://bucket/raw/youtube/video_stats/collected_date=2026-07-23/run_id=x/video_stats.ndjson",
        expected_record_count=3,
        pipeline_run_id="run1",
        collected_date="2026-07-23",
        conn=conn,
        settings=make_settings(),
    )
    assert result["status"] == "success"
    assert result["loaded_count"] == 3
    assert result["reconciliation_status"] == "matched"
    assert conn.committed >= 1
    assert any("COPY INTO" in sql for sql, _ in cur.executed)


def test_copy_count_mismatch():
    cur = FakeCursor(count_before=0, copy_rows=[("f", "LOADED", 3, 3, 1, 0)], copy_columns=_COPY_COLS)
    conn = FakeConn(cur)
    result = sl.copy_s3_object_to_raw(
        "s3://bucket/raw/youtube/video_stats/collected_date=2026-07-23/run_id=x/video_stats.ndjson",
        expected_record_count=5,  # 예상과 다름
        pipeline_run_id="run1",
        collected_date="2026-07-23",
        conn=conn,
        settings=make_settings(),
    )
    assert result["status"] == "count_mismatch"
    assert result["reconciliation_status"] == "count_mismatch"
    assert result["loaded_count"] == 3


def test_copy_already_loaded_skips_copy():
    cur = FakeCursor(count_before=1)  # 이미 성공 이력 존재
    conn = FakeConn(cur)
    result = sl.copy_s3_object_to_raw(
        "s3://bucket/raw/youtube/video_stats/collected_date=2026-07-23/run_id=x/video_stats.ndjson",
        expected_record_count=3,
        pipeline_run_id="run1",
        collected_date="2026-07-23",
        conn=conn,
        settings=make_settings(),
    )
    assert result["status"] == "already_loaded"
    assert not any("COPY INTO" in sql for sql, _ in cur.executed)


def test_copy_failure_raises_and_records_audit_without_secret():
    cur = FakeCursor(count_before=0, fail_on="COPY INTO",
                     fail_message="db error password=topsecret")
    conn = FakeConn(cur)
    with pytest.raises(sl.LoaderError) as exc:
        sl.copy_s3_object_to_raw(
            "s3://bucket/raw/youtube/video_stats/collected_date=2026-07-23/run_id=x/video_stats.ndjson",
            expected_record_count=3,
            pipeline_run_id="run1",
            collected_date="2026-07-23",
            conn=conn,
            settings=make_settings(password="topsecret"),
        )
    assert "topsecret" not in str(exc.value)
    # 실패 상태가 감사 테이블 UPDATE 로 기록됨
    failed_updates = [
        params for sql, params in cur.executed
        if sql.strip().startswith("UPDATE") and params and params[0] == sl.STATUS_FAILED
    ]
    assert failed_updates, "failed status not recorded in audit"


def test_audit_finalize_targets_single_row_by_audit_id():
    # 동일 run/S3 key 의 이전 started 행이 있어도, 최종 UPDATE 는 AUDIT_ID 로만 대상 지정.
    cur = FakeCursor(count_before=0, copy_rows=[("f", "LOADED", 3, 3, 1, 0)], copy_columns=_COPY_COLS)
    conn = FakeConn(cur)
    sl.copy_s3_object_to_raw(
        "s3://bucket/raw/youtube/video_stats/collected_date=2026-07-23/run_id=x/video_stats.ndjson",
        expected_record_count=3,
        pipeline_run_id="run1",
        collected_date="2026-07-23",
        conn=conn,
        settings=make_settings(),
        audit_id="AID-123",
    )

    insert = next((p for s, p in cur.executed if s.strip().startswith("INSERT")), None)
    update = next(((s, p) for s, p in cur.executed if s.strip().startswith("UPDATE")), None)
    assert insert is not None and "AID-123" in insert            # INSERT 에 AUDIT_ID 기록
    assert update is not None
    update_sql, update_params = update
    assert "WHERE AUDIT_ID = %s" in update_sql                   # AUDIT_ID 로만 대상 지정
    assert "STATUS = %s" not in update_sql.split("WHERE")[1]     # WHERE 절에 status 조건 없음
    assert update_params[-1] == "AID-123"                        # 현재 시도의 AUDIT_ID
