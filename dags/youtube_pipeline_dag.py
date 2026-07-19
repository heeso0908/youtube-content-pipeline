import os
import sys
from datetime import datetime

from airflow.decorators import dag, task

sys.path.append("/opt/airflow/scripts")

from db import upsert_video_stats  # noqa: E402
from youtube_client import collect_channel_video_stats  # noqa: E402


@dag(
    dag_id="youtube_pipeline",
    schedule="@daily",
    start_date=datetime(2026, 7, 1),
    catchup=False,
    default_args={"retries": 2},
    tags=["youtube", "personal-project"],
)
def youtube_pipeline():
    @task
    def extract_video_data(**context) -> list[dict]:
        api_key = os.environ["YOUTUBE_API_KEY"]
        channel_ids = [c.strip() for c in os.environ["YOUTUBE_CHANNEL_IDS"].split(",") if c.strip()]

        all_rows: list[dict] = []
        for channel_id in channel_ids:
            all_rows.extend(collect_channel_video_stats(channel_id, api_key))
        return all_rows

    @task
    def load_to_postgres(rows: list[dict], **context) -> None:
        collected_date = context["ds"]
        inserted = upsert_video_stats(rows, collected_date)
        print(f"upserted {inserted} rows for {collected_date}")

    load_to_postgres(extract_video_data())


youtube_pipeline()
