# Windows PowerShell: [외부 서비스 불필요] Python 단위 테스트
$ErrorActionPreference = "Stop"
docker compose run --rm airflow-scheduler pytest /opt/airflow/tests/unit -q
