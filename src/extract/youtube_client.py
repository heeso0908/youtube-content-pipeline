"""YouTube Data API 수집 모듈.

수집 흐름:
    channels.list      → 채널의 uploads playlist ID 조회
    playlistItems.list → 업로드 영상 ID 목록 조회 (페이지네이션, lookback 필터)
    videos.list        → 영상 메타데이터/통계 배치 조회 (50개 단위)

원칙:
    - 수집 단계에서 분석용 지표를 계산하지 않는다. API 원본 구조(payload)를 보존한다.
    - 오류 메시지에 API Key/Secret 을 포함하지 않는다(요청 params 를 로깅하지 않음).
    - videos.list 결과는 API 응답 순서가 아니라 입력 video_ids 순서로 반환한다.

업로드 playlist 는 최신순으로 반환된다고 가정한다(YouTube 기본 동작).
이 가정에 근거해 lookback 필터에서 조기 종료를 수행한다.
"""
from __future__ import annotations

import calendar
import logging
from datetime import datetime

import requests

from src.common.timeutils import now_utc

logger = logging.getLogger(__name__)

BASE_URL = "https://www.googleapis.com/youtube/v3"
_PLAYLIST_PAGE_SIZE = 50
_VIDEOS_BATCH_SIZE = 50
_REQUEST_TIMEOUT = 15


class YouTubeAPIError(Exception):
    """HTTP/전송 계층 오류 (요청 실패, 비정상 상태코드)."""


class YouTubeResponseError(Exception):
    """응답 구조 오류 (기대한 필드/항목 부재)."""


def _request(path: str, params: dict, session=None) -> dict:
    """YouTube API GET 요청. 오류 시 Key 를 노출하지 않는 예외로 변환."""
    http = session if session is not None else requests
    try:
        resp = http.get(f"{BASE_URL}/{path}", params=params, timeout=_REQUEST_TIMEOUT)
    except requests.RequestException as exc:  # 네트워크/타임아웃 등
        # exc 문자열에 URL 은 있을 수 있으나 params(key 포함)는 넣지 않는다.
        raise YouTubeAPIError(f"YouTube API request to '{path}' failed") from exc

    status = getattr(resp, "status_code", None)
    if status != 200:
        raise YouTubeAPIError(f"YouTube API '{path}' returned HTTP {status}")

    try:
        return resp.json()
    except ValueError as exc:
        raise YouTubeResponseError(f"YouTube API '{path}' returned invalid JSON") from exc


def get_uploads_playlist_id(channel_id: str, api_key: str, session=None) -> str:
    """채널의 uploads playlist ID 를 조회."""
    if not channel_id or not channel_id.strip():
        raise ValueError("channel_id must not be empty")

    data = _request(
        "channels",
        {"key": api_key, "id": channel_id, "part": "contentDetails"},
        session,
    )
    items = data.get("items") or []
    if not items:
        raise YouTubeResponseError(f"No channel found for channel_id={channel_id}")

    try:
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    except (KeyError, TypeError, IndexError) as exc:
        raise YouTubeResponseError(
            f"uploads playlist not found in channel response for channel_id={channel_id}"
        ) from exc

    if not uploads:
        raise YouTubeResponseError(
            f"uploads playlist is empty for channel_id={channel_id}"
        )
    return uploads


def _parse_iso(ts: str | None) -> datetime | None:
    """ISO-8601(예: 2026-07-20T10:00:00Z) 을 tz-aware datetime 으로 파싱. 실패 시 None."""
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _subtract_months(dt: datetime, months: int) -> datetime:
    """calendar-month 기준으로 months 개월 전 시각을 계산(일자는 말일로 클램프)."""
    zero_based = dt.month - 1 - months
    year = dt.year + zero_based // 12
    month = zero_based % 12 + 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def get_video_ids(
    channel_id: str,
    api_key: str,
    max_videos: int,
    lookback_months: int | None,
    session=None,
) -> list[str]:
    """업로드 영상 ID 목록 조회.

    - max_videos 개까지 최신순으로 수집
    - lookback_months 가 양수이면 해당 기간 이내 영상만 (calendar month 기준)
    - lookback_months 가 0/None 이면 기간 제한 없음
    - 중복 제거, 조회 순서 유지, 빈 값 제외
    """
    if max_videos <= 0:
        raise ValueError("max_videos must be a positive integer")

    uploads_playlist_id = get_uploads_playlist_id(channel_id, api_key, session)

    cutoff: datetime | None = None
    if lookback_months:
        cutoff = _subtract_months(now_utc(), lookback_months)

    collected: list[str] = []
    seen: set[str] = set()
    page_token: str | None = None
    reached_cutoff = False

    while True:
        params = {
            "key": api_key,
            "playlistId": uploads_playlist_id,
            "part": "contentDetails",
            "maxResults": _PLAYLIST_PAGE_SIZE,
        }
        if page_token:
            params["pageToken"] = page_token

        data = _request("playlistItems", params, session)

        for item in data.get("items", []):
            details = item.get("contentDetails") or {}
            video_id = details.get("videoId")
            if not video_id or video_id in seen:
                continue

            if cutoff is not None:
                published = _parse_iso(details.get("videoPublishedAt"))
                if published is not None and published < cutoff:
                    # 최신순 가정 → 이후 항목은 모두 기간 밖. 조기 종료.
                    reached_cutoff = True
                    break

            seen.add(video_id)
            collected.append(video_id)
            if len(collected) >= max_videos:
                break

        page_token = data.get("nextPageToken")
        if reached_cutoff or len(collected) >= max_videos or not page_token:
            break

    return collected[:max_videos]


def _chunk(seq: list[str], size: int):
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def get_video_details(video_ids: list[str], api_key: str, session=None) -> list[dict]:
    """영상 상세 정보를 videos.list 로 배치 조회.

    - 50개 단위로 분할 호출
    - 입력 video_ids 순서로 결과 반환 (API 응답 순서에 의존하지 않음)
    - 입력의 중복은 첫 등장 순서로 1회만 반환
    - 삭제/비공개 등으로 응답에 없는 ID 는 warning 로그 후 결과에서 제외
    """
    if not video_ids:
        return []

    # 입력 순서를 유지한 채 중복 제거
    ordered_unique: list[str] = []
    seen: set[str] = set()
    for vid in video_ids:
        if vid and vid not in seen:
            seen.add(vid)
            ordered_unique.append(vid)

    by_id: dict[str, dict] = {}
    for batch in _chunk(ordered_unique, _VIDEOS_BATCH_SIZE):
        data = _request(
            "videos",
            {
                "key": api_key,
                "id": ",".join(batch),
                "part": "snippet,contentDetails,statistics",
            },
            session,
        )
        for item in data.get("items", []):
            item_id = item.get("id")
            if item_id:
                by_id[item_id] = item

    missing = [vid for vid in ordered_unique if vid not in by_id]
    if missing:
        logger.warning(
            "videos.list response missing %d video id(s): %s",
            len(missing),
            ", ".join(missing),
        )

    return [by_id[vid] for vid in ordered_unique if vid in by_id]
