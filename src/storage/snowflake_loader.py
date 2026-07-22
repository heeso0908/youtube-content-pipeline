"""S3 객체를 Snowflake RAW 로 적재하는 로더 (COPY INTO).

- snowflake.connector 는 지연 import (연결 없이 SQL 생성/파싱/테스트 가능)
- 멱등성: 감사 테이블의 사전 확인(already_loaded) + COPY load metadata (FORCE 미사용)
- reconciliation: 예상 수집 건수 vs 적재 행 수 비교
- 감사 테이블(PIPELINE_RUN_AUDIT)에 실행 이력 기록
- 오류 메시지에 Secret 을 남기지 않는다.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

from src.config import SnowflakeSettings, load_snowflake_settings

logger = logging.getLogger(__name__)

# 감사 상태값
STATUS_STARTED = "started"
STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
STATUS_ALREADY = "already_loaded"
STATUS_MISMATCH = "count_mismatch"

# reconciliation 상태값
RECON_MATCHED = "matched"
RECON_MISMATCH = "count_mismatch"
RECON_ALREADY = "already_loaded"


class LoaderError(Exception):
    """Snowflake 적재 실패."""


@dataclass
class LoadResult:
    status: str
    source_file: str
    expected_count: int
    loaded_count: int
    reconciliation_status: str
    pipeline_run_id: str
    loaded_at: str

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "source_file": self.source_file,
            "expected_count": self.expected_count,
            "loaded_count": self.loaded_count,
            "reconciliation_status": self.reconciliation_status,
            "pipeline_run_id": self.pipeline_run_id,
            "loaded_at": self.loaded_at,
        }


# ── 순수 헬퍼 (연결 없이 테스트 가능) ─────────────────────────

def parse_s3_uri(s3_uri: str) -> tuple[str, str]:
    """s3://bucket/key → (bucket, key)."""
    parsed = urlparse(s3_uri)
    if parsed.scheme != "s3" or not parsed.netloc:
        raise ValueError(f"invalid s3 uri: {s3_uri}")
    return parsed.netloc, parsed.path.lstrip("/")


def stage_relative_path(object_key: str, s3_raw_prefix: str) -> str:
    """External Stage URL(=s3://bucket/<prefix>/) 기준의 상대 경로 계산."""
    prefix = (s3_raw_prefix or "").strip("/")
    if prefix and object_key.startswith(prefix + "/"):
        return object_key[len(prefix) + 1 :]
    return object_key


def build_copy_sql(settings: SnowflakeSettings, stage_path: str) -> str:
    """특정 stage 파일을 RAW VARIANT 로 적재하는 COPY INTO SQL 생성.

    NDJSON 각 라인($1)이 {payload, _metadata} 객체이므로 그대로 보존하며,
    조회 편의를 위한 최소 컬럼만 metadata 에서 추출한다(타입 캐스팅 최소).
    """
    db = settings.database
    raw = settings.raw_schema
    table = settings.raw_table
    fq_stage = f"@{db}.{settings.stage}"
    fq_format = f"{db}.{raw}.{settings.file_format}"
    return (
        f"COPY INTO {db}.{raw}.{table}\n"
        f"  (PAYLOAD, METADATA, SOURCE_FILE, FILE_ROW_NUMBER, LOADED_AT,\n"
        f"   PIPELINE_RUN_ID, COLLECTED_DATE, SCHEMA_VERSION)\n"
        f"FROM (\n"
        f"  SELECT\n"
        f"    $1:payload,\n"
        f"    $1:_metadata,\n"
        f"    METADATA$FILENAME,\n"
        f"    METADATA$FILE_ROW_NUMBER,\n"
        f"    CURRENT_TIMESTAMP(),\n"
        f"    $1:_metadata:pipeline_run_id::string,\n"
        f"    TRY_TO_DATE($1:_metadata:collected_date::string),\n"
        f"    $1:_metadata:schema_version::string\n"
        f"  FROM {fq_stage}/{stage_path}\n"
        f")\n"
        f"FILE_FORMAT = (FORMAT_NAME = {fq_format})\n"
        f"ON_ERROR = 'ABORT_STATEMENT'"
    )


def parse_copy_result(columns: list[str], rows: list[tuple]) -> int:
    """COPY INTO 결과에서 적재 행 수(rows_loaded 합계)를 계산.

    파일이 이미 load metadata 에 있어 스킵되면 rows_loaded 컬럼이 없거나 0 이 된다.
    """
    lowered = [c.lower() for c in columns]
    if "rows_loaded" not in lowered:
        return 0
    idx = lowered.index("rows_loaded")
    total = 0
    for row in rows:
        try:
            total += int(row[idx])
        except (TypeError, ValueError, IndexError):
            continue
    return total


def reconciliation_status(expected: int, loaded: int) -> str:
    return RECON_MATCHED if expected == loaded else RECON_MISMATCH


def sanitize_error(text: str, secrets=()) -> str:
    """오류 메시지에서 알려진 Secret 을 마스킹하고 길이를 제한."""
    cleaned = " ".join(str(text).split())
    for secret in secrets:
        if secret:
            cleaned = cleaned.replace(secret, "***")
    return cleaned[:1000]


# ── 오케스트레이션 ───────────────────────────────────────────

def copy_s3_object_to_raw(
    s3_uri: str,
    expected_record_count: int,
    pipeline_run_id: str,
    collected_date: str,
    *,
    conn=None,
    settings: SnowflakeSettings | None = None,
    dag_run_id: str | None = None,
    execution_date: str | None = None,
    audit_id: str | None = None,
) -> dict:
    """S3 NDJSON 객체 하나를 Snowflake RAW 로 적재하고 결과 dict 반환."""
    settings = settings or load_snowflake_settings()
    _, object_key = parse_s3_uri(s3_uri)
    stage_path = stage_relative_path(object_key, settings.s3_raw_prefix)
    started_at = datetime.now(timezone.utc)
    # 감사 시도별 고유 식별자. 최종 UPDATE 는 이 값으로 정확히 한 행만 갱신한다.
    audit_id = audit_id or str(uuid.uuid4())

    own_conn = conn is None
    if own_conn:
        conn = _connect(settings)

    try:
        with conn.cursor() as cur:
            _audit_start(cur, settings, audit_id, dag_run_id, pipeline_run_id,
                         execution_date, expected_record_count, object_key, started_at)

            if _already_loaded(cur, settings, object_key):
                _audit_finalize(cur, settings, audit_id,
                                status=STATUS_ALREADY, loaded=0,
                                recon=RECON_ALREADY, error=None)
                conn.commit()
                logger.info("object already loaded, skipping: %s", object_key)
                return _result(STATUS_ALREADY, object_key, expected_record_count, 0,
                               RECON_ALREADY, pipeline_run_id).as_dict()

            cur.execute(build_copy_sql(settings, stage_path))
            rows = cur.fetchall()
            columns = [c[0] for c in cur.description] if cur.description else []
            loaded = parse_copy_result(columns, rows)

            recon = reconciliation_status(expected_record_count, loaded)
            status = STATUS_SUCCESS if recon == RECON_MATCHED else STATUS_MISMATCH
            _audit_finalize(cur, settings, audit_id,
                            status=status, loaded=loaded, recon=recon, error=None)
            conn.commit()

            if recon != RECON_MATCHED:
                logger.warning("count mismatch for %s: expected=%d loaded=%d",
                               object_key, expected_record_count, loaded)
            return _result(status, object_key, expected_record_count, loaded,
                           recon, pipeline_run_id).as_dict()

    except Exception as exc:
        message = sanitize_error(str(exc), secrets=[settings.password])
        try:
            with conn.cursor() as cur:
                _audit_finalize(cur, settings, audit_id,
                                status=STATUS_FAILED, loaded=0, recon=None, error=message)
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        raise LoaderError(f"COPY INTO failed for {object_key}: {message}") from exc
    finally:
        if own_conn:
            try:
                conn.close()
            except Exception:
                pass


def _result(status, key, expected, loaded, recon, run_id) -> LoadResult:
    return LoadResult(
        status=status,
        source_file=key,
        expected_count=expected,
        loaded_count=loaded,
        reconciliation_status=recon,
        pipeline_run_id=run_id,
        loaded_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def _connect(settings: SnowflakeSettings):
    import snowflake.connector  # 지연 import

    return snowflake.connector.connect(
        account=settings.account,
        user=settings.user,
        password=settings.password,
        role=settings.role,
        warehouse=settings.warehouse,
        database=settings.database,
    )


def _audit_table(settings: SnowflakeSettings) -> str:
    return f"{settings.database}.{settings.monitoring_schema}.{settings.audit_table}"


def _audit_start(cur, settings, audit_id, dag_run_id, pipeline_run_id, execution_date,
                 source_count, object_key, started_at) -> None:
    cur.execute(
        f"INSERT INTO {_audit_table(settings)} "
        f"(AUDIT_ID, DAG_RUN_ID, PIPELINE_RUN_ID, EXECUTION_DATE, SOURCE_RECORD_COUNT, "
        f"S3_OBJECT_KEY, STARTED_AT, STATUS) "
        f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (audit_id, dag_run_id, pipeline_run_id, execution_date, source_count,
         object_key, started_at, STATUS_STARTED),
    )


def _already_loaded(cur, settings, object_key) -> bool:
    """이전 실행에서 이 객체가 성공적으로 적재된 적이 있는지 감사 테이블로 확인."""
    cur.execute(
        f"SELECT COUNT(*) FROM {_audit_table(settings)} "
        f"WHERE S3_OBJECT_KEY = %s AND STATUS IN (%s, %s)",
        (object_key, STATUS_SUCCESS, STATUS_ALREADY),
    )
    row = cur.fetchone()
    return bool(row and row[0] and int(row[0]) > 0)


def _audit_finalize(cur, settings, audit_id, *,
                    status, loaded, recon, error) -> None:
    # AUDIT_ID 로 정확히 현재 시도 한 행만 갱신 (동일 run/S3 key 의 이전 started 행에 영향 없음)
    cur.execute(
        f"UPDATE {_audit_table(settings)} SET "
        f"STATUS = %s, SNOWFLAKE_LOADED_COUNT = %s, RECONCILIATION_STATUS = %s, "
        f"ERROR_MESSAGE = %s, FINISHED_AT = %s "
        f"WHERE AUDIT_ID = %s",
        (status, loaded, recon, error, datetime.now(timezone.utc), audit_id),
    )
