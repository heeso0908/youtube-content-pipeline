"""시간대 정책 유틸리티.

프로젝트의 시간 정책(.env.example 참고):
    collected_at   = 실제 수집 시각 = UTC ISO-8601 (예: 2026-07-22T15:30:00Z)
    collected_date = 콘텐츠 운영 업무 날짜 = Asia/Seoul 기준 YYYY-MM-DD
    loaded_at      = Stage 3(Snowflake 적재)에서 생성 = UTC

시스템 로컬 시간에 암묵적으로 의존하지 않도록 항상 timezone-aware datetime 을 사용한다.
KST 는 DST 가 없는 고정 UTC+9 이므로 tz 데이터베이스 없이 고정 오프셋으로 처리한다
(Windows 등에서 tzdata 의존성을 제거하기 위한 결정).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

# Asia/Seoul (KST) — 한국 표준시는 UTC+9, DST 없음.
KST = timezone(timedelta(hours=9))


def now_utc() -> datetime:
    """현재 시각을 timezone-aware UTC datetime 으로 반환."""
    return datetime.now(timezone.utc)


def to_iso_utc(dt: datetime) -> str:
    """timezone-aware datetime 을 UTC ISO-8601(Z 접미사) 문자열로 변환."""
    if dt.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_business_date_kst(dt: datetime) -> str:
    """timezone-aware datetime 을 Asia/Seoul 기준 업무 날짜(YYYY-MM-DD)로 변환."""
    if dt.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return dt.astimezone(KST).strftime("%Y-%m-%d")
