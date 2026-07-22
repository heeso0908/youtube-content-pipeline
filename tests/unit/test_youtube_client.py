from datetime import datetime, timezone

import pytest

from src.extract import youtube_client as yc
from tests.fixtures.youtube_api_responses import (
    FakeSession,
    channels_response,
    channels_response_empty,
    channels_response_no_uploads,
    playlist_page,
    video_item,
)

API_KEY = "TEST_SECRET_KEY"


# ── get_uploads_playlist_id ──────────────────────────────────

def test_uploads_playlist_id_parsed():
    session = FakeSession(channels_response=channels_response("UU_abc"))
    assert yc.get_uploads_playlist_id("UC_x", API_KEY, session) == "UU_abc"


def test_uploads_playlist_id_empty_channel_raises():
    with pytest.raises(ValueError):
        yc.get_uploads_playlist_id("  ", API_KEY, FakeSession())


def test_uploads_playlist_id_no_channel_raises():
    session = FakeSession(channels_response=channels_response_empty())
    with pytest.raises(yc.YouTubeResponseError):
        yc.get_uploads_playlist_id("UC_x", API_KEY, session)


def test_uploads_playlist_id_missing_uploads_raises():
    session = FakeSession(channels_response=channels_response_no_uploads())
    with pytest.raises(yc.YouTubeResponseError):
        yc.get_uploads_playlist_id("UC_x", API_KEY, session)


def test_channels_http_error_raises_without_leaking_key():
    session = FakeSession(status_override={"channels": 403})
    with pytest.raises(yc.YouTubeAPIError) as exc:
        yc.get_uploads_playlist_id("UC_x", API_KEY, session)
    assert API_KEY not in str(exc.value)


# ── get_video_ids ────────────────────────────────────────────

def _session_with_pages(pages):
    return FakeSession(channels_response=channels_response("UU_x"), playlist_pages=pages)


def test_video_ids_pagination():
    pages = [
        playlist_page([("v1", "2026-07-20T09:00:00Z"), ("v2", "2026-07-19T09:00:00Z")], "tok"),
        playlist_page([("v3", "2026-07-18T09:00:00Z")]),
    ]
    ids = yc.get_video_ids("UC_x", API_KEY, max_videos=50, lookback_months=0, session=_session_with_pages(pages))
    assert ids == ["v1", "v2", "v3"]


def test_video_ids_dedup_preserves_order():
    pages = [
        playlist_page([("v3", "2026-07-20T09:00:00Z"), ("v1", "2026-07-19T09:00:00Z")], "tok"),
        playlist_page([("v1", "2026-07-19T09:00:00Z"), ("v2", "2026-07-18T09:00:00Z")]),
    ]
    ids = yc.get_video_ids("UC_x", API_KEY, max_videos=50, lookback_months=0, session=_session_with_pages(pages))
    assert ids == ["v3", "v1", "v2"]


def test_video_ids_max_videos_limit():
    pages = [playlist_page([(f"v{i}", "2026-07-20T09:00:00Z") for i in range(5)])]
    ids = yc.get_video_ids("UC_x", API_KEY, max_videos=3, lookback_months=0, session=_session_with_pages(pages))
    assert ids == ["v0", "v1", "v2"]


def test_video_ids_max_videos_non_positive_raises():
    with pytest.raises(ValueError):
        yc.get_video_ids("UC_x", API_KEY, max_videos=0, lookback_months=0, session=FakeSession())


def test_video_ids_lookback_filters_and_stops(monkeypatch):
    monkeypatch.setattr(yc, "now_utc", lambda: datetime(2026, 7, 23, tzinfo=timezone.utc))
    pages = [
        playlist_page(
            [
                ("v1", "2026-07-20T09:00:00Z"),  # 기간 내
                ("v2", "2026-07-10T09:00:00Z"),  # 기간 내
                ("v3", "2026-05-01T09:00:00Z"),  # 기간 밖 → 조기 종료
                ("v4", "2026-07-22T09:00:00Z"),  # 종료 이후이므로 제외
            ]
        )
    ]
    ids = yc.get_video_ids("UC_x", API_KEY, max_videos=50, lookback_months=1, session=_session_with_pages(pages))
    assert ids == ["v1", "v2"]


def test_video_ids_lookback_zero_no_limit(monkeypatch):
    monkeypatch.setattr(yc, "now_utc", lambda: datetime(2026, 7, 23, tzinfo=timezone.utc))
    pages = [playlist_page([("v1", "2020-01-01T09:00:00Z"), ("v2", "2019-01-01T09:00:00Z")])]
    ids = yc.get_video_ids("UC_x", API_KEY, max_videos=50, lookback_months=0, session=_session_with_pages(pages))
    assert ids == ["v1", "v2"]


# ── get_video_details ────────────────────────────────────────

def test_video_details_empty_input_returns_empty():
    assert yc.get_video_details([], API_KEY, FakeSession()) == []


def test_video_details_single_batch_one_call():
    ids = [f"v{i}" for i in range(50)]
    vm = {i: video_item(i) for i in ids}
    session = FakeSession(videos_map=vm)
    result = yc.get_video_details(ids, API_KEY, session)
    assert len(result) == 50
    assert len(session.videos_batches) == 1


def test_video_details_splits_over_50():
    ids = [f"v{i}" for i in range(51)]
    vm = {i: video_item(i) for i in ids}
    session = FakeSession(videos_map=vm)
    result = yc.get_video_details(ids, API_KEY, session)
    assert len(result) == 51
    assert [len(b) for b in session.videos_batches] == [50, 1]


def test_video_details_returns_input_order():
    # 입력 순서: c, a, b / map(=응답) 순서: a, b, c
    vm = {"a": video_item("a"), "b": video_item("b"), "c": video_item("c")}
    session = FakeSession(videos_map=vm)
    result = yc.get_video_details(["c", "a", "b"], API_KEY, session)
    assert [r["id"] for r in result] == ["c", "a", "b"]


def test_video_details_dedup_input():
    vm = {"a": video_item("a"), "b": video_item("b")}
    session = FakeSession(videos_map=vm)
    result = yc.get_video_details(["a", "a", "b"], API_KEY, session)
    assert [r["id"] for r in result] == ["a", "b"]


def test_video_details_missing_ids_omitted():
    vm = {"a": video_item("a"), "c": video_item("c")}  # b 없음(삭제/비공개 가정)
    session = FakeSession(videos_map=vm)
    result = yc.get_video_details(["a", "b", "c"], API_KEY, session)
    assert [r["id"] for r in result] == ["a", "c"]


def test_video_details_tolerates_missing_stats():
    vm = {"a": video_item("a", like_count=None, comment_count=None)}
    session = FakeSession(videos_map=vm)
    result = yc.get_video_details(["a"], API_KEY, session)
    assert "likeCount" not in result[0]["statistics"]
    assert "viewCount" in result[0]["statistics"]
