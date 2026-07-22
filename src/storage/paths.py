"""로컬 Raw 파일 경로 구성.

권장 로컬 경로:
    <base_dir>/collected_date=YYYY-MM-DD/run_id=<sanitized-run-id>/video_stats.ndjson

원본 pipeline_run_id 는 레코드 메타데이터에 보존하고, 경로에는 정제값을 사용한다.
"""
from __future__ import annotations

from pathlib import Path

from src.common.run_id import sanitize_run_id

DEFAULT_FILENAME = "video_stats.ndjson"


def build_local_raw_path(
    base_dir: str | Path,
    collected_date: str,
    pipeline_run_id: str,
    filename: str = DEFAULT_FILENAME,
) -> Path:
    safe_run_id = sanitize_run_id(pipeline_run_id)
    return (
        Path(base_dir)
        / f"collected_date={collected_date}"
        / f"run_id={safe_run_id}"
        / filename
    )
