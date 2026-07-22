FROM apache/airflow:2.9.3-python3.11

# ─────────────────────────────────────────────────────────────
# #1 Airflow 의존성 보호
#   - Airflow 버전을 명시적으로 고정하고, 공식 constraints 를 적용해
#     추가 라이브러리 설치가 Airflow 의존성을 바꾸지 않도록 한다.
#   - apache/airflow 이미지는 ${HOME}/constraints.txt 를 제공하지 않으므로
#     Airflow 2.9.3 / Python 3.11 공식 constraints(불변 git 태그 URL)를 사용한다.
#   - constraints 가 각 패키지 버전을 잠그므로 requirements.txt 는 이름만 명시한다.
#     (버전 재현성은 이 constraints 파일이 보장 — 태그가 불변)
# ─────────────────────────────────────────────────────────────
ARG AIRFLOW_VERSION=2.9.3
ARG PYTHON_VERSION=3.11
ARG CONSTRAINTS_URL="https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"

COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir \
    "apache-airflow==${AIRFLOW_VERSION}" \
    -r /requirements.txt \
    --constraint "${CONSTRAINTS_URL}"

# 빌드 타임 스모크 체크: Airflow 가 2.9.3 으로 유지되는지 + 핵심 라이브러리 import
RUN airflow version \
    && python -c "import boto3, snowflake.connector, dotenv, requests"

# ─────────────────────────────────────────────────────────────
# #2 dbt 격리 설치 (선택안 A: airflow 사용자 홈 아래 쓰기 가능 경로)
#   - dbt-snowflake 는 Airflow 와 의존성이 충돌할 수 있어 별도 venv 에 설치한다.
#   - /home/airflow 는 airflow 사용자가 소유하므로 권한 문제 없이 생성 가능.
#   - DAG / Makefile / 스크립트는 모두 ${DBT_VENV}/bin/dbt 경로를 동일하게 사용한다.
# ─────────────────────────────────────────────────────────────
ENV DBT_VENV=/home/airflow/.dbt-venv
COPY requirements-dbt.txt /requirements-dbt.txt
RUN python -m venv "${DBT_VENV}" \
    && "${DBT_VENV}/bin/pip" install --no-cache-dir --upgrade pip wheel setuptools \
    && "${DBT_VENV}/bin/pip" install --no-cache-dir -r /requirements-dbt.txt \
    && "${DBT_VENV}/bin/dbt" --version
