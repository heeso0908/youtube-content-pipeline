# Windows PowerShell: Local Sample Mode 실행
#
# 외부 서비스(YouTube API / AWS S3) 없이 Stage 2 핵심 로직을 검증한다:
#   샘플 NDJSON 로드 → Raw 검증 → NDJSON 재작성(data/raw 에 영구 저장)
#   → 재로딩 → 레코드 수 비교 → S3 객체 키 생성
#
# 주의: 이 스크립트는 "외부 서비스 없이 전체 파이프라인 검증"을 수행하지 않는다.
#   Snowflake 적재/dbt 실행은 snowflake_sample / cloud 모드의 범위다.
#
# NOTE: 콘솔 출력 문구는 Windows PowerShell(비 UTF-8 콘솔)에서 깨지지 않도록 영문으로 둔다.
$ErrorActionPreference = "Stop"

# 호스트 데이터 폴더 보장 (컨테이너의 /opt/airflow/data 와 볼륨 연결됨)
New-Item -ItemType Directory -Force -Path ".\data\raw" | Out-Null

Write-Host "[Local Sample Mode] Running local validation without external services." -ForegroundColor Cyan
docker compose run --rm --no-deps `
    -e RUN_MODE=local_sample `
    --entrypoint python `
    airflow-scheduler -m src.local_sample

Write-Host ""
Write-Host "== Generated host files under .\data\raw ==" -ForegroundColor Cyan
$files = Get-ChildItem -Recurse -File .\data\raw -ErrorAction SilentlyContinue
if ($files) {
    $files | ForEach-Object { Write-Host "  $($_.FullName)" }
} else {
    Write-Host "  (no files) - check the volume mount or the run output." -ForegroundColor Yellow
}
