-- 04_create_storage_integration.sql
-- 실행 역할: 관리자 (ACCOUNTADMIN — Storage Integration 생성 권한 필요)
-- 목적: S3 접근을 위한 Storage Integration 생성.
--
-- 절차 순서(자세한 내용은 docs/runbook.md):
--   1) 이 SQL 로 Integration 생성
--   2) DESC INTEGRATION 으로 STORAGE_AWS_IAM_USER_ARN / STORAGE_AWS_EXTERNAL_ID 확인
--   3) AWS 콘솔/CLI 에서 IAM Role + Trust Policy 설정 (Runbook)
--   4) 생성된 AWS IAM Role ARN 을 STORAGE_AWS_ROLE_ARN 에 반영
--
-- 허용 위치를 raw prefix 로 제한(최소권한).

USE ROLE ACCOUNTADMIN;

CREATE STORAGE INTEGRATION IF NOT EXISTS ${SNOWFLAKE_STORAGE_INTEGRATION}
  TYPE = EXTERNAL_STAGE
  STORAGE_PROVIDER = 'S3'
  ENABLED = TRUE
  STORAGE_AWS_ROLE_ARN = '${STORAGE_AWS_ROLE_ARN}'
  STORAGE_ALLOWED_LOCATIONS = ('s3://${S3_BUCKET}/${S3_RAW_PREFIX}/');

GRANT USAGE ON INTEGRATION ${SNOWFLAKE_STORAGE_INTEGRATION} TO ROLE ${SNOWFLAKE_PIPELINE_ROLE};

-- 연결 정보 확인 (AWS IAM 신뢰 관계 설정에 필요한 값 조회):
-- DESC INTEGRATION ${SNOWFLAKE_STORAGE_INTEGRATION};
