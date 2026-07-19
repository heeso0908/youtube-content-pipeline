import requests

BASE_URL = "https://www.googleapis.com/youtube/v3"


def get_recent_video_ids(channel_id: str, api_key: str, max_results: int = 10) -> list[str]:
    resp = requests.get(
        f"{BASE_URL}/search",
        params={
            "key": api_key,
            "channelId": channel_id,
            "part": "id",
            "order": "date",
            "type": "video",
            "maxResults": max_results,
        },
        timeout=10,
    )
    resp.raise_for_status()
    return [item["id"]["videoId"] for item in resp.json().get("items", [])]


def get_video_stats(video_ids: list[str], api_key: str) -> list[dict]:
    if not video_ids:
        return []
    resp = requests.get(
        f"{BASE_URL}/videos",
        params={
            "key": api_key,
            "id": ",".join(video_ids),
            "part": "snippet,statistics",
        },
        timeout=10,
    )
    resp.raise_for_status()

    rows = []
    for item in resp.json().get("items", []):
        snippet = item["snippet"]
        stats = item.get("statistics", {})
        rows.append(
            {
                "video_id": item["id"],
                "channel_id": snippet["channelId"],
                "title": snippet["title"],
                "published_at": snippet["publishedAt"],
                "view_count": int(stats.get("viewCount", 0)),
                "like_count": int(stats.get("likeCount", 0)),
                "comment_count": int(stats.get("commentCount", 0)),
            }
        )
    return rows


def collect_channel_video_stats(channel_id: str, api_key: str, max_results: int = 10) -> list[dict]:
    video_ids = get_recent_video_ids(channel_id, api_key, max_results)
    return get_video_stats(video_ids, api_key)
