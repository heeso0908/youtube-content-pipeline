import os

import psycopg2
from psycopg2.extras import execute_values


def get_connection():
    return psycopg2.connect(
        host=os.environ["DWH_DB_HOST"],
        port=os.environ["DWH_DB_PORT"],
        dbname=os.environ["DWH_DB_NAME"],
        user=os.environ["DWH_DB_USER"],
        password=os.environ["DWH_DB_PASSWORD"],
    )


UPSERT_SQL = """
INSERT INTO raw_video_stats (
    video_id, channel_id, title, published_at,
    view_count, like_count, comment_count, collected_date
)
VALUES %s
ON CONFLICT (video_id, collected_date) DO UPDATE SET
    view_count = EXCLUDED.view_count,
    like_count = EXCLUDED.like_count,
    comment_count = EXCLUDED.comment_count;
"""


def upsert_video_stats(rows: list[dict], collected_date: str) -> int:
    if not rows:
        return 0

    values = [
        (
            r["video_id"],
            r["channel_id"],
            r["title"],
            r["published_at"],
            r["view_count"],
            r["like_count"],
            r["comment_count"],
            collected_date,
        )
        for r in rows
    ]

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            execute_values(cur, UPSERT_SQL, values)
        conn.commit()
    finally:
        conn.close()

    return len(values)
