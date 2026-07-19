CREATE TABLE IF NOT EXISTS raw_video_stats (
    video_id       TEXT NOT NULL,
    channel_id     TEXT NOT NULL,
    title          TEXT,
    published_at   TIMESTAMP,
    view_count     BIGINT,
    like_count     BIGINT,
    comment_count  BIGINT,
    collected_date DATE NOT NULL,
    PRIMARY KEY (video_id, collected_date)
);
