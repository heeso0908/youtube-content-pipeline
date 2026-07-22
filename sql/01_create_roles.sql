-- 01_create_roles.sql
-- 실행 역할: 관리자 (SECURITYADMIN 또는 ACCOUNTADMIN)
-- 목적: 파이프라인 런타임/분석 역할 생성. 반복 실행 안전(IF NOT EXISTS).
--
-- Airflow 일상 실행에는 SYSADMIN 을 사용하지 않는다. 아래 커스텀 역할을 사용한다.

USE ROLE SECURITYADMIN;

CREATE ROLE IF NOT EXISTS ${SNOWFLAKE_PIPELINE_ROLE}
  COMMENT = 'YouTube 파이프라인 런타임(수집/적재/감사) 최소권한 역할';

CREATE ROLE IF NOT EXISTS ${SNOWFLAKE_ANALYST_ROLE}
  COMMENT = 'BI/분석 조회 역할(MARTS 등)';

-- 관리 편의를 위해 SYSADMIN 계층에 연결(선택)
GRANT ROLE ${SNOWFLAKE_PIPELINE_ROLE} TO ROLE SYSADMIN;
GRANT ROLE ${SNOWFLAKE_ANALYST_ROLE} TO ROLE SYSADMIN;

-- 운영자 계정에 역할 부여가 필요하면 아래를 사용(placeholder)
-- GRANT ROLE ${SNOWFLAKE_PIPELINE_ROLE} TO USER <PIPELINE_SERVICE_USER>;
