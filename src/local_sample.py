"""Local Sample Mode 실행기.

외부 서비스(YouTube API / AWS S3) 없이 Stage 2 핵심 로직을 검증한다:
    샘플 NDJSON 로드 → Raw 검증 → NDJSON 재작성(호스트 data/raw 에 영구 저장)
    → 재로딩 → 레코드 수 비교 → S3 객체 키 생성

출력 파일은 임시 디렉터리가 아니라 프로젝트 data/raw 아래에 남긴다(볼륨으로 호스트에 노출):
    data/raw/collected_date=YYYY-MM-DD/run_id=<sanitized-run-id>/video_stats.ndjson

Snowflake 적재/dbt 실행은 수행하지 않는다(그건 snowflake_sample / cloud 모드의 범위).
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

from src.config import DEFAULT_LOCAL_RAW_DIR, RAW_SCHEMA_VERSION, normalize_prefix
from src.storage.ndjson_writer import read_ndjson, write_ndjson
from src.storage.paths import build_local_raw_path
from src.storage.s3_client import build_s3_object_key
from src.validation.raw_validator import validate_raw_records

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_FILE = REPO_ROOT / "sample_data" / "youtube_video_stats_sample.ndjson"
_LOCAL_RUN_ID = "local_sample__manual"
_S3_PREFIX = "raw/youtube/video_stats"


def _resolve_raw_dir() -> Path:
    """LOCAL_RAW_DATA_DIR(기본 data/raw)을 저장소 루트 기준 절대 경로로 해석."""
    base = Path(DEFAULT_LOCAL_RAW_DIR)
    return base if base.is_absolute() else REPO_ROOT / base


def main() -> int:
    print("[Local Sample Mode] 외부 서비스 없이 로컬 검증을 시작합니다.")

    if not SAMPLE_FILE.exists():
        print(f"ERROR: sample file not found: {SAMPLE_FILE}", file=sys.stderr)
        return 1

    records = read_ndjson(SAMPLE_FILE)

    result = validate_raw_records(records, expected_max=len(records))
    for warning in result["warnings"]:
        print(f"  warning: {warning}")
    if not result["is_valid"]:
        print("Local Sample Mode FAILED: validation errors", file=sys.stderr)
        for err in result["errors"]:
            print(f"  error: {err}", file=sys.stderr)
        return 1

    raw_dir = _resolve_raw_dir()

    # 실제 파이프라인과 동일하게 collected_date(=run) 단위로 파일을 남긴다.
    by_date: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_date[record["_metadata"]["collected_date"]].append(record)

    written_total = 0
    reloaded_total = 0
    outputs: list[tuple[Path, bool, int, str]] = []

    for collected_date, date_records in sorted(by_date.items()):
        out_path = build_local_raw_path(raw_dir, collected_date, _LOCAL_RUN_ID)
        write_ndjson(date_records, out_path)
        reloaded = read_ndjson(out_path)

        if len(reloaded) != len(date_records):
            print(
                f"Local Sample Mode FAILED: record count mismatch for {collected_date} "
                f"(written={len(date_records)}, reloaded={len(reloaded)})",
                file=sys.stderr,
            )
            return 1

        object_key = build_s3_object_key(
            normalize_prefix(_S3_PREFIX), collected_date, _LOCAL_RUN_ID, "video_stats.ndjson"
        )
        written_total += len(date_records)
        reloaded_total += len(reloaded)
        outputs.append((out_path, out_path.exists(), len(date_records), object_key))

    print("")
    print("Local Sample Mode completed successfully.")
    print(f"Schema version: {RAW_SCHEMA_VERSION}")
    print(f"Records validated: {result['record_count']}")
    print(f"NDJSON records written: {written_total}")
    print(f"NDJSON records reloaded: {reloaded_total}")
    print("")
    print("Output files (host path):")
    for out_path, exists, count, object_key in outputs:
        display = _relative_to_repo(out_path)
        print(f"  - {display}  (exists={exists}, records={count})")
        print(f"      S3 object key: {object_key}")
    print("")
    print("External API calls: skipped")
    print("AWS S3 upload: skipped")
    return 0


def _relative_to_repo(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


if __name__ == "__main__":
    raise SystemExit(main())
