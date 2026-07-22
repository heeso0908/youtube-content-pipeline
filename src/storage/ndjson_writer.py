"""NDJSON 파일 생성 (원자적 쓰기).

- UTF-8, 한 줄에 JSON 객체 하나, ensure_ascii=False 로 한글 보존
- 임시 파일에 기록 후 fsync → 최종 파일명으로 원자적 교체(Path.replace)
- 쓰기 실패 시 임시 파일을 제거하고, 기존 정상 최종 파일은 손상시키지 않음
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)


class NDJSONWriteError(Exception):
    """NDJSON 쓰기 실패."""


def write_ndjson(records: list[dict], output_path: str | Path) -> Path:
    """records 를 NDJSON 으로 output_path 에 원자적으로 기록.

    빈 레코드 목록은 불완전/무의미한 파일 생성을 막기 위해 예외로 처리한다.
    """
    if not records:
        raise NDJSONWriteError("no records to write (empty record list)")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(output_path.name + ".tmp")

    try:
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
            for record in records:
                line = json.dumps(record, ensure_ascii=False)
                fh.write(line)
                fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
    except (TypeError, ValueError, OSError) as exc:
        _safe_remove(tmp_path)
        raise NDJSONWriteError(f"failed to write NDJSON to {output_path}: {exc}") from exc

    try:
        tmp_path.replace(output_path)  # Windows/Linux 모두에서 원자적 교체
    except OSError as exc:
        _safe_remove(tmp_path)
        raise NDJSONWriteError(
            f"failed to finalize NDJSON at {output_path}: {exc}"
        ) from exc

    logger.info("wrote %d NDJSON record(s) to %s", len(records), output_path)
    return output_path


def read_ndjson(path: str | Path) -> list[dict]:
    """NDJSON 파일을 레코드 목록으로 로드 (재로딩/검증용)."""
    path = Path(path)
    records: list[dict] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def _safe_remove(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:  # 정리 실패는 원래 오류를 가리지 않도록 무시
        logger.warning("could not remove temp file %s", path)
