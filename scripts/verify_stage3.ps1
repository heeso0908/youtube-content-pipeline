# Windows PowerShell: Stage 3 오프라인 검증 (Docker Python 3.11)
#
# 수행: 단위 테스트 + 8개 SQL strict 렌더링 + 미해결 placeholder 검사 + Loader import
# 미수행: 실제 AWS/Snowflake 연결(Storage Integration, LIST @stage, COPY INTO 등)
#
# 사용법:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\scripts\verify_stage3.ps1
$fail = $false

Write-Host "== [1/2] Docker Python 3.11 unit tests ==" -ForegroundColor Cyan
docker compose run --rm --no-deps --entrypoint python airflow-scheduler -m pytest /opt/airflow/tests/unit -q
if ($LASTEXITCODE -ne 0) { $fail = $true }

Write-Host ""
Write-Host "== [2/2] SQL strict render + placeholder check + loader import ==" -ForegroundColor Cyan
docker compose run --rm --no-deps --entrypoint python airflow-scheduler /opt/airflow/scripts/verify_stage3.py
if ($LASTEXITCODE -ne 0) { $fail = $true }

Write-Host ""
if ($fail) {
    Write-Host "STAGE 3 VERIFY: FAILURE" -ForegroundColor Red
    exit 1
}
Write-Host "STAGE 3 VERIFY: SUCCESS (external AWS/Snowflake checks NOT performed)" -ForegroundColor Green
exit 0
