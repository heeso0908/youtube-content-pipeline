"""Raw 레코드 구성.

각 NDJSON 레코드는 API 원본 구조를 보존한 payload 와 수집 메타데이터를 담는다:
    {
      "payload":   { "id": ..., "snippet": {}, "contentDetails": {}, "statistics": {} },
      "_metadata": { "collected_at", "collected_date", "pipeline_run_id", "schema_version" }
    }
수집 단계에서 통계 문자열을 정수로 캐스팅하지 않는다(타입 변환은 dbt staging 단계).
"""
from __future__ import annotations

from datetime import datetime

from src.common.timeutils import to_business_date_kst, to_iso_utc


def build_raw_records(
    video_items: list[dict],
    *,
    collected_at: datetime,
    pipeline_run_id: str,
    schema_version: str,
) -> list[dict]:
    """videos.list 원본 항목 목록에 수집 메타데이터를 부착한 Raw 레코드 목록 생성.

    collected_at 은 timezone-aware datetime(UTC 권장). 하나의 실행에서 모든 레코드는
    동일한 collected_at / collected_date 를 공유한다.
    """
    collected_at_iso = to_iso_utc(collected_at)          # UTC ISO-8601
    collected_date = to_business_date_kst(collected_at)  # Asia/Seoul 업무 날짜

    records: list[dict] = []
    for item in video_items:
        records.append(
            {
                "payload": item,
                "_metadata": {
                    "collected_at": collected_at_iso,
                    "collected_date": collected_date,
                    "pipeline_run_id": pipeline_run_id,
                    "schema_version": schema_version,
                },
            }
        )
    return records
