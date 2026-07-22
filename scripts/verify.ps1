# Windows PowerShell: Stage 1 검증
#   Airflow 2.9.3 유지 + 의존성 정합(pip check) + dbt 설치 확인
$ErrorActionPreference = "Stop"

Write-Host "== airflow version ==" -ForegroundColor Cyan
docker compose run --rm airflow-scheduler airflow version

Write-Host "== pip check ==" -ForegroundColor Cyan
docker compose run --rm airflow-scheduler python -m pip check

Write-Host "== dbt --version ==" -ForegroundColor Cyan
docker compose run --rm airflow-scheduler /home/airflow/.dbt-venv/bin/dbt --version
