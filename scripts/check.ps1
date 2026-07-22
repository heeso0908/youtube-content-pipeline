# Windows PowerShell: 외부 연결(YouTube/AWS/Snowflake) 점검
$ErrorActionPreference = "Stop"
docker compose run --rm airflow-scheduler python /opt/airflow/scripts/check_connections.py
