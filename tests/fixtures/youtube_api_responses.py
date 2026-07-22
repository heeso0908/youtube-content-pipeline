"""테스트용 YouTube API 응답 빌더와 Fake HTTP 세션.

실제 네트워크 호출 없이 channels.list / playlistItems.list / videos.list 를 흉내낸다.
"""
from __future__ import annotations


class FakeResponse:
    def __init__(self, status_code: int, json_data=None, *, invalid_json: bool = False):
        self.status_code = status_code
        self._json = json_data
        self._invalid_json = invalid_json

    def json(self):
        if self._invalid_json:
            raise ValueError("invalid json")
        return self._json


class FakeSession:
    """path(끝부분)에 따라 응답을 라우팅하는 Fake requests 세션.

    channels_response : channels.list 응답 dict
    playlist_pages    : playlistItems.list 페이지 dict 목록(순서대로 반환)
    videos_map        : {video_id: video_item} — /videos 는 요청된 id 중
                        map 에 존재하는 항목을 map 삽입 순서로 반환(입력 순서 재정렬 검증용)
    status_override   : {"channels"|"playlistItems"|"videos": status_code}
    """

    def __init__(
        self,
        channels_response: dict | None = None,
        playlist_pages: list[dict] | None = None,
        videos_map: dict | None = None,
        status_override: dict | None = None,
    ):
        self.channels_response = channels_response or {}
        self.playlist_pages = list(playlist_pages or [])
        self.videos_map = videos_map or {}
        self.status_override = status_override or {}

        self.calls: list[tuple[str, dict]] = []
        self.videos_batches: list[list[str]] = []
        self._playlist_idx = 0

    def get(self, url: str, params=None, timeout=None):
        params = params or {}
        endpoint = url.rsplit("/", 1)[-1]
        self.calls.append((endpoint, params))

        status = self.status_override.get(endpoint, 200)
        if status != 200:
            return FakeResponse(status, {})

        if endpoint == "channels":
            return FakeResponse(200, self.channels_response)

        if endpoint == "playlistItems":
            if self._playlist_idx < len(self.playlist_pages):
                page = self.playlist_pages[self._playlist_idx]
                self._playlist_idx += 1
            else:
                page = {"items": []}
            return FakeResponse(200, page)

        if endpoint == "videos":
            requested = [v for v in params.get("id", "").split(",") if v]
            self.videos_batches.append(requested)
            requested_set = set(requested)
            items = [
                self.videos_map[vid]
                for vid in self.videos_map
                if vid in requested_set
            ]
            return FakeResponse(200, {"items": items})

        return FakeResponse(404, {})


# ── 응답 빌더 ────────────────────────────────────────────────

def channels_response(uploads_playlist_id: str = "UU_sample") -> dict:
    return {
        "items": [
            {"contentDetails": {"relatedPlaylists": {"uploads": uploads_playlist_id}}}
        ]
    }


def channels_response_empty() -> dict:
    return {"items": []}


def channels_response_no_uploads() -> dict:
    return {"items": [{"contentDetails": {"relatedPlaylists": {}}}]}


def playlist_page(entries: list[tuple[str, str]], next_page_token: str | None = None) -> dict:
    """entries: [(video_id, video_published_at_iso), ...]"""
    page = {
        "items": [
            {"contentDetails": {"videoId": vid, "videoPublishedAt": published}}
            for vid, published in entries
        ]
    }
    if next_page_token:
        page["nextPageToken"] = next_page_token
    return page


def video_item(
    video_id: str,
    *,
    title: str = "제목",
    view_count: str = "100",
    like_count: str | None = "10",
    comment_count: str | None = "5",
    live: str = "none",
) -> dict:
    snippet = {
        "channelId": "UC_test",
        "channelTitle": "테스트 채널",
        "title": title,
        "publishedAt": "2026-07-10T09:00:00Z",
        "liveBroadcastContent": live,
    }
    statistics = {"viewCount": view_count}
    if like_count is not None:
        statistics["likeCount"] = like_count
    if comment_count is not None:
        statistics["commentCount"] = comment_count
    return {
        "id": video_id,
        "snippet": snippet,
        "contentDetails": {"duration": "PT5M0S"},
        "statistics": statistics,
    }
