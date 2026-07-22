-- 08_create_monitoring_tables.sql
-- 실행 역할: 관리자 (SYSADMIN) 또는 스키마 소유 역할
-- 목적: 파이프라인 실행 감사 테이블 생성 + 런타임 역할에 기록 권한 부여.

USE ROLE SYSADMIN;
USE DATABASE ${SNOWFLAKE_DATABASE};

CREATE TABLE IF NOT EXISTS ${SNOWFLAKE_MONITORING_SCHEMA}.PIPELINE_RUN_AUDIT (
    AUDIT_ID                STRING,   -- 감사 시도별 고유 UUID (최종 UPDATE 대상 식별)
    DAG_RUN_ID              STRING,
    PIPELINE_RUN_ID         STRING,
    EXECUTION_DATE          STRING,
    SOURCE_RECORD_COUNT     NUMBER,
    S3_OBJECT_KEY           STRING,
    SNOWFLAKE_LOADED_COUNT  NUMBER,
    STARTED_AT              TIMESTAMP_TZ,
    FINISHED_AT             TIMESTAMP_TZ,
    STATUS                  STRING,   -- started | success | failed | already_loaded | count_mismatch
    RECONCILIATION_STATUS   STRING,   -- matched | count_mismatch | already_loaded
    ERROR_MESSAGE           STRING
);

-- 런타임 역할: 감사 테이블 기록(SELECT/INSERT/UPDATE).
GRANT SELECT, INSERT, UPDATE
  ON TABLE ${SNOWFLAKE_DATABASE}.${SNOWFLAKE_MONITORING_SCHEMA}.PIPELINE_RUN_AUDIT
  TO ROLE ${SNOWFLAKE_PIPELINE_ROLE};
