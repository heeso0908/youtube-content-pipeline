"""Stage 3 클라우드 스모크: 업로드한 샘플 NDJSON 을 실제로 Snowflake RAW 로 COPY.

컨테이너에서 실행하며, .env 로 주입된 SNOWFLAKE_*/S3_* 환경변수를 사용한다.
S3 객체 키는 S3_BUCKET + S3_RAW_PREFIX + 샘플 파일명으로 구성한다.
expected(예상 건수)는 로컬 샘플 파일 라인 수로 계산 → reconciliation 확인.

실행:
  docker compose run --rm --no-deps --entrypoint python airflow-scheduler \
    /opt/airflow/scripts/cloud_copy_smoke.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, "/opt/airflow")

from src.config import ConfigError, load_snowflake_settings, normalize_prefix  # noqa: E402
from src.storage.snowflake_loader import LoaderError, copy_s3_object_to_raw  # noqa: E402

SAMPLE_FILENAME = "youtube_video_stats_sample.ndjson"
SAMPLE_PATH = Path("/opt/airflow/sample_data") / SAMPLE_FILENAME


def main() -> int:
    bucket = os.getenv("S3_BUCKET")
    prefix = normalize_prefix(os.getenv("S3_RAW_PREFIX", "raw/youtube/video_stats"))
    if not bucket or bucket.startswith("<"):
        print("ERROR: S3_BUCKET is not set in .env", file=sys.stderr)
        return 1

    s3_uri = f"s3://{bucket}/{prefix}/{SAMPLE_FILENAME}"
    expected = sum(1 for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip())

    print(f"S3 URI    : {s3_uri}")
    print(f"Expected  : {expected}")

    try:
        settings = load_snowflake_settings()
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 1

    try:
        result = copy_s3_object_to_raw(
            s3_uri,
            expected_record_count=expected,
            pipeline_run_id="manual_smoke",
            collected_date="2026-07-22",
            settings=settings,
        )
    except LoaderError as exc:
        print(f"LOADER ERROR: {exc}", file=sys.stderr)
        return 1

    print("RESULT:")
    for key, value in result.items():
        print(f"  {key}: {value}")

    return 0 if result["status"] in ("success", "already_loaded") else 1


if __name__ == "__main__":
    raise SystemExit(main())
