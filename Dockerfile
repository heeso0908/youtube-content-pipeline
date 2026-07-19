FROM apache/airflow:2.9.3-python3.11

USER airflow

RUN pip install --no-cache-dir \
    requests==2.32.3 \
    psycopg2-binary==2.9.9 \
    pandas==2.2.2
