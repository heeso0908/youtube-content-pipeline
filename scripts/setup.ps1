# Windows PowerShell: .env 생성 안내 + Docker 이미지 빌드
$ErrorActionPreference = "Stop"

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "Created .env from .env.example. Please fill in the values." -ForegroundColor Yellow
}

docker compose build
