# Runbook — AWS S3 ↔ Snowflake 연결 및 Stage 3 적재

Snowflake Storage Integration 과 External Stage 는 SQL 로 관리한다.
AWS IAM 정책, IAM Role, Trust Policy 설정은 AWS 콘솔 또는 CLI 가 필요하다.
이번 MVP 에서는 AWS 측 설정을 아래 절차로 재현 가능하게 문서화하며, 향후 Terraform
또는 CloudFormation 으로 자동화할 수 있다.

> 아래 모든 실제 계정 ID / ARN / External ID 는 **placeholder** 다. 실제 값으로 치환하되
> 저장소에는 커밋하지 않는다(.env 사용).

관련 환경변수: `.env` (`.env.example` 참고) · SQL: [sql/](../sql/) · 로더: [src/storage/snowflake_loader.py](../src/storage/snowflake_loader.py)

---

## 0. SQL 렌더링 (placeholder 치환)

`sql/*.sql` 는 `${VAR}` placeholder 를 사용한다. 실행 전 렌더링해 확인한다:

```powershell
docker compose run --rm --no-deps --entrypoint python airflow-scheduler `
  -m src.storage.sql_render sql/04_create_storage_integration.sql
```

렌더링 결과를 Snowsight 에 붙여넣어 실행하거나, 값 확인 후 원본을 직접 실행한다.

## 초기화 SQL 실행 순서와 역할

| # | 파일 | 실행 역할 |
|---|------|-----------|
| 1 | `01_create_roles.sql` | SECURITYADMIN |
| 2 | `02_create_database_and_schemas.sql` | SYSADMIN |
| 3 | `03_create_warehouse.sql` | SYSADMIN |
| 4 | `04_create_storage_integration.sql` | ACCOUNTADMIN |
| 5 | `05_create_file_format.sql` | SYSADMIN |
| 6 | `06_create_external_stage.sql` | SYSADMIN |
| 7 | `07_create_raw_tables.sql` | SYSADMIN |
| 8 | `08_create_monitoring_tables.sql` | SYSADMIN |

관리자 역할은 **초기 설정 시에만** 사용한다. Airflow 런타임은 `YT_PIPELINE_ROLE` 로 실행한다.

---

## AWS ↔ Snowflake 신뢰 관계 설정 (10단계)

> **순서 주의(닭-달걀 관계)**: Storage Integration 은 `STORAGE_AWS_ROLE_ARN`(AWS Role ARN)을
> 필요로 하고, AWS Role 의 Trust Policy 는 Integration 의 `EXTERNAL_ID` 를 필요로 한다.
> 권장 방식: **IAM Role 이름을 먼저 정한다**(ARN = `arn:aws:iam::<AWS_ACCOUNT_ID>:role/<ROLE_NAME>`).
> AWS 계정 ID 와 역할 이름을 알면 Role 을 실제로 만들기 전에도 ARN 을 확정할 수 있으므로,
> 그 ARN 으로 Integration 을 만든 뒤(2단계) → `DESC INTEGRATION`(3단계)로 EXTERNAL_ID 를 얻어
> → 같은 이름으로 IAM Role/Trust 를 만든다(5~7단계). ARN 을 나중에 바꿔야 하면
> `ALTER STORAGE INTEGRATION ... SET STORAGE_AWS_ROLE_ARN='...'` 로 갱신한다.
> (SYSADMIN 이 스테이지를 만들 수 있도록 Integration USAGE 를 SYSADMIN 에 부여하는 것은
>  `sql/04` 에 포함되어 있다.)

### 1. S3 버킷 및 prefix 확인
- 버킷: `s3://<S3_BUCKET>/`
- raw prefix: `<S3_RAW_PREFIX>` (기본 `raw/youtube/video_stats`)
- 버킷은 비공개 + S3 Block Public Access 활성.

### 2. Snowflake Storage Integration 생성
- `sql/04_create_storage_integration.sql` 실행 (ACCOUNTADMIN).
- `STORAGE_ALLOWED_LOCATIONS` 는 `s3://<S3_BUCKET>/<S3_RAW_PREFIX>/` 로 제한(최소권한).

### 3. `DESC INTEGRATION` 실행
```sql
DESC INTEGRATION YT_S3_INTEGRATION;
```
다음 두 값을 기록한다:
- `STORAGE_AWS_IAM_USER_ARN` → 예: `arn:aws:iam::<SNOWFLAKE_AWS_ACCOUNT>:user/<snowflake-user>`
- `STORAGE_AWS_EXTERNAL_ID` → 예: `<EXTERNAL_ID>`

### 4. Snowflake IAM User ARN 과 External ID 확인
- 위 3단계의 두 값을 AWS Trust Policy 에 사용한다.

### 5. AWS IAM Role 생성
- 이름 예: `SNOWFLAKE_S3_ROLE`
- 신뢰 주체: Snowflake IAM User(3단계의 ARN).

### 6. S3 최소 권한 정책 연결 (Role 에 부착)
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "SnowflakeReadRawPrefix",
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:GetObjectVersion"],
      "Resource": "arn:aws:s3:::<S3_BUCKET>/<S3_RAW_PREFIX>/*"
    },
    {
      "Sid": "SnowflakeListBucketRawPrefix",
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": "arn:aws:s3:::<S3_BUCKET>",
      "Condition": { "StringLike": { "s3:prefix": ["<S3_RAW_PREFIX>/*"] } }
    }
  ]
}
```
> COPY INTO(읽기 적재)만 필요하므로 쓰기 권한은 부여하지 않는다.

### 7. Trust Policy 설정 (Role 의 신뢰 관계)
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "AWS": "<STORAGE_AWS_IAM_USER_ARN>" },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": { "sts:ExternalId": "<STORAGE_AWS_EXTERNAL_ID>" }
      }
    }
  ]
}
```

### 8. Snowflake Integration 의 `STORAGE_AWS_ROLE_ARN` 반영
- 5단계에서 만든 Role 의 ARN 을 `.env` 의 `STORAGE_AWS_ROLE_ARN` 에 넣고,
  `04_create_storage_integration.sql` 을 렌더링해 재실행(또는 `ALTER STORAGE INTEGRATION ... SET STORAGE_AWS_ROLE_ARN='...'`).

### 9. External Stage 생성
- `sql/06_create_external_stage.sql` 실행.

### 10. `LIST @stage` 로 연결 확인
```sql
LIST @RAW.YT_S3_STAGE;
```
Stage 2 가 업로드한 NDJSON 객체가 보이면 연결 성공.

---

## Stage 3 적재 실행 (로더)

`src/storage/snowflake_loader.copy_s3_object_to_raw()` 가 다음을 수행한다:
1. 감사 테이블에 `started` 기록
2. 동일 S3 객체가 이미 성공 적재됐는지 확인 → 있으면 `already_loaded` 로 종료
3. `COPY INTO`(FORCE 미사용) 실행 → 적재 행 수 파싱
4. 예상 수집 건수와 비교 → `matched` / `count_mismatch`
5. 감사 테이블 최종 상태 기록

### 재처리(reprocessing) 절차
동일 파일을 의도적으로 다시 적재해야 하는 경우:
1. 원인 확인(왜 재적재가 필요한지).
2. 해당 `S3_OBJECT_KEY` 의 감사 이력을 확인.
3. 필요 시 RAW 에서 해당 `SOURCE_FILE` 행 삭제:
   ```sql
   DELETE FROM RAW.YOUTUBE_VIDEO_STATS WHERE SOURCE_FILE ILIKE '%<stage_path>';
   ```
4. Snowflake load metadata 를 무시해야 하면 `COPY ... FORCE=TRUE` 를 **일회성으로만** 사용.
   (기본 파이프라인은 `FORCE` 를 사용하지 않는다.)
5. 재적재 후 감사/reconciliation 재확인.

---

## 점검 항목 (실패 시)

| 증상 | 확인 |
|------|------|
| `LIST @stage` 실패 | Storage Integration ARN/External ID, Trust Policy, 허용 위치 |
| COPY 0 files | 이미 load metadata 에 적재됨(정상 skip) 또는 stage 경로 오타 |
| `count_mismatch` | S3 NDJSON 라인 수 vs 적재 행 수, `ON_ERROR` 로 인한 부분 실패 여부 |
| 권한 오류 | `YT_PIPELINE_ROLE` 의 stage/table/warehouse USAGE·적재 권한 |
