"""Raw 레코드 검증.

구조화된 결과(dict)를 반환한다:
    {"is_valid": bool, "record_count": int, "duplicate_count": int,
     "warnings": [str, ...], "errors": [str, ...]}

오류(errors): 파이프라인을 진행하면 안 되는 구조적 문제
경고(warnings): 정상 처리 가능하지만 기록해 둘 사항(누락 가능 필드 등)
"""
from __future__ import annotations

import json
import re
from collections import Counter

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# UTC(Z 또는 +00:00) 등 offset 을 포함한 ISO-8601 (timezone-aware) 여부 확인용
_TZ_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$")

_OPTIONAL_STAT_FIELDS = ("likeCount", "commentCount")
_OPTIONAL_SNIPPET_FIELDS = ("tags", "description", "categoryId")


def _is_json_serializable(obj) -> bool:
    try:
        json.dumps(obj, ensure_ascii=False)
        return True
    except (TypeError, ValueError):
        return False


def validate_raw_records(records, *, expected_max: int | None = None) -> dict:
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(records, list) or len(records) == 0:
        return {
            "is_valid": False,
            "record_count": 0,
            "duplicate_count": 0,
            "warnings": warnings,
            "errors": ["record list is empty"],
        }

    record_count = len(records)

    if expected_max is not None and record_count > expected_max:
        errors.append(
            f"record_count {record_count} abnormally exceeds expected max {expected_max}"
        )

    # 중복 판정은 (video_id, collected_date) 복합키로 한다.
    # 한 run 은 하나의 collected_date 를 가지므로, 이는 "동일 실행 내 video ID 중복"과
    # 동치이면서, 여러 날짜 스냅샷을 담은 파일에서 오탐을 내지 않는다.
    keys: list[tuple] = []

    for idx, record in enumerate(records):
        loc = f"record[{idx}]"

        if not isinstance(record, dict):
            errors.append(f"{loc} is not an object")
            continue

        payload = record.get("payload")
        metadata = record.get("_metadata")

        vid = None
        # payload 검증
        if payload is None or not isinstance(payload, dict):
            errors.append(f"{loc} missing 'payload'")
        else:
            vid = payload.get("id")
            if not vid:
                errors.append(f"{loc} missing 'payload.id'")
            elif not isinstance(vid, str) or vid.strip() == "":
                errors.append(f"{loc} 'payload.id' is empty")
                vid = None
            else:
                _check_optional_fields(payload, loc, warnings)

        # metadata 검증
        collected_date = None
        if metadata is None or not isinstance(metadata, dict):
            errors.append(f"{loc} missing '_metadata'")
        else:
            _check_metadata(metadata, loc, errors)
            collected_date = metadata.get("collected_date")

        if vid:
            keys.append((vid, collected_date))

        # JSON 직렬화 검증
        if not _is_json_serializable(record):
            errors.append(f"{loc} is not JSON-serializable")

    # 동일 실행(=동일 collected_date) 내 video ID 중복
    duplicate_count = len(keys) - len(set(keys))
    if duplicate_count > 0:
        counts = Counter(keys)
        dupes = sorted({vid for (vid, _), cnt in counts.items() if cnt > 1})
        errors.append(f"duplicate video ids within run: {', '.join(dupes)}")

    return {
        "is_valid": len(errors) == 0,
        "record_count": record_count,
        "duplicate_count": duplicate_count,
        "warnings": warnings,
        "errors": errors,
    }


def _check_metadata(metadata: dict, loc: str, errors: list[str]) -> None:
    collected_at = metadata.get("collected_at")
    collected_date = metadata.get("collected_date")

    if not metadata.get("pipeline_run_id"):
        errors.append(f"{loc} missing '_metadata.pipeline_run_id'")
    if not metadata.get("schema_version"):
        errors.append(f"{loc} missing '_metadata.schema_version'")

    if not collected_at:
        errors.append(f"{loc} missing '_metadata.collected_at'")
    elif not _TZ_ISO_RE.match(str(collected_at)):
        errors.append(
            f"{loc} '_metadata.collected_at' is not a timezone-aware ISO-8601 timestamp"
        )

    if not collected_date:
        errors.append(f"{loc} missing '_metadata.collected_date'")
    elif not _DATE_RE.match(str(collected_date)):
        errors.append(
            f"{loc} '_metadata.collected_date' is not in YYYY-MM-DD format"
        )


def _check_optional_fields(payload: dict, loc: str, warnings: list[str]) -> None:
    snippet = payload.get("snippet") or {}
    statistics = payload.get("statistics") or {}

    for fld in _OPTIONAL_STAT_FIELDS:
        if fld not in statistics:
            warnings.append(f"{loc} missing optional 'statistics.{fld}'")
    for fld in _OPTIONAL_SNIPPET_FIELDS:
        if fld not in snippet:
            warnings.append(f"{loc} missing optional 'snippet.{fld}'")

    live = snippet.get("liveBroadcastContent")
    if live and live != "none":
        warnings.append(f"{loc} non-standard content type: liveBroadcastContent={live}")
