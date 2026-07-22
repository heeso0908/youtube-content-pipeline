# YouTube Analytics Pipeline — 실행 명령 모음 (선택적 편의 도구)
#
# Makefile 은 cp/test/grep/awk/Bash 에 의존하므로 Git Bash / WSL 사용자를 위한
# 선택 사항이다. Windows PowerShell 사용자는 scripts/*.ps1 을 사용한다.
# 프로젝트의 필수 실행 경로는 Makefile 에만 의존하지 않는다. (README 참고)
#
# dbt 는 이미지 내 격리 venv 에 설치되어 있다: /home/airflow/.dbt-venv/bin/dbt

DBT := /home/airflow/.dbt-venv/bin/dbt

.PHONY: help setup start stop verify check local-test snowflake-sample-run cloud-run dbt-build reset

help:  ## 사용 가능한 명령 목록
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

setup:  ## .env 생성 안내 + Docker 이미지 빌드
	@test -f .env || (cp .env.example .env && echo ".env 를 생성했습니다. 값을 채워주세요.")
	docker compose build

start:  ## Airflow 등 컨테이너 기동
	docker compose up -d

stop:  ## 컨테이너 중지
	docker compose down

verify:  ## Stage 1 검증: Airflow 2.9.3 유지 + 의존성 정합 + dbt 설치 확인
	docker compose run --rm airflow-scheduler airflow version
	docker compose run --rm airflow-scheduler python -m pip check
	docker compose run --rm airflow-scheduler $(DBT) --version

check:  ## 외부 연결(YouTube/AWS/Snowflake) 점검
	docker compose run --rm airflow-scheduler python /opt/airflow/scripts/check_connections.py

# ── 실행 모드 (Sample Mode 범위 구분) ─────────────────────────
local-test:  ## [외부 서비스 불필요] Python 단위 테스트 + 로컬 NDJSON/스키마/타임존 검증
	docker compose run --rm airflow-scheduler pytest /opt/airflow/tests/unit -q

snowflake-sample-run:  ## [Snowflake 필요, API/S3 불필요] 샘플 NDJSON → 테스트 RAW → dbt build
	docker compose run --rm airflow-scheduler bash /opt/airflow/scripts/run_snowflake_sample.sh

cloud-run:  ## [전체] YouTube API → S3 → Snowflake → dbt 실제 파이프라인 트리거
	docker compose run --rm airflow-scheduler airflow dags trigger youtube_analytics_pipeline

dbt-build:  ## dbt build (run + test) 실행 — Snowflake 필요
	docker compose run --rm airflow-scheduler $(DBT) build --project-dir /opt/airflow/dbt --profiles-dir /opt/airflow/dbt

reset:  ## 로컬 컨테이너/볼륨 초기화 (주의: 데이터 삭제)
	docker compose down -v
