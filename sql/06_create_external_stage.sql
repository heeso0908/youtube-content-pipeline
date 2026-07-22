-- 06_create_external_stage.sql
-- 실행 역할: 관리자 (SYSADMIN) 또는 스키마 소유 역할
-- 목적: S3 raw prefix 를 가리키는 External Stage 생성.
--   URL 을 raw prefix 로 지정하므로, COPY 시 stage 상대경로는 prefix 를 제외한 값을 사용한다.
--   (src/storage/snowflake_loader.py 가 동일 규칙으로 상대경로를 계산)

USE ROLE SYSADMIN;
USE DATABASE ${SNOWFLAKE_DATABASE};

CREATE STAGE IF NOT EXISTS ${SNOWFLAKE_RAW_SCHEMA}.YT_S3_STAGE
  STORAGE_INTEGRATION = ${SNOWFLAKE_STORAGE_INTEGRATION}
  URL = 's3://${S3_BUCKET}/${S3_RAW_PREFIX}/'
  FILE_FORMAT = ${SNOWFLAKE_RAW_SCHEMA}.YT_JSON_FORMAT
  COMMENT = 'YouTube raw S3 landing zone';

GRANT USAGE ON STAGE ${SNOWFLAKE_DATABASE}.${SNOWFLAKE_RAW_SCHEMA}.YT_S3_STAGE
  TO ROLE ${SNOWFLAKE_PIPELINE_ROLE};

-- 연결 확인:
-- LIST @${SNOWFLAKE_RAW_SCHEMA}.YT_S3_STAGE;
