# YouTube 콘텐츠 성과 애널리틱스 ELT 파이프라인 — 기획안

- **최초 작성일**: 2026-07-22
- **검토 갱신일**: 2026-07-23 (Stage 1~3 구현·검증 상태 재정리)
- **목표 직무**: 애널리틱스 엔지니어 (Analytics Engineer)
- **한 줄 요약**: YouTube 성과 데이터를 **Airflow → S3(원본 보존) → Snowflake RAW → dbt(ELT: staging→marts)** 로 적재·변환해 신뢰할 수 있는 분석 마트를 만들고, **BI가 Snowflake MARTS를 직접 조회**하며, 그 위에서 콘텐츠 운영 액션아이템까지 도출하는 **재현 가능한** 파이프라인.

---

## 1. 프로젝트 개요

### 목적
YouTube 채널의 영상 성과 지표를 매일 수집·적재하고, 웨어하우스 안에서 지표로 변환해 콘텐츠 의사결정을 지원한다. 단순 수집·적재를 넘어 **원본 보존 → ELT 변환 → 데이터 품질 검증 → 분석 마트 → 대시보드 → 운영 액션**까지 연결한, **다른 환경에서도 재현 가능한** 애널리틱스 엔지니어링 프로젝트로 완성한다.

### 목표
1. **엔지니어링(ELT)**: S3에 API 원본을 보존하고, Snowflake+dbt로 웨어하우스 내부에서 변환(ELT). Audit·reconciliation·멱등성으로 신뢰성을 보증.
2. **분석(마트 위의 Analytics)**: dbt로 테스트·문서화된 마트를 기반으로 인사이트를 도출해 **검증 가능한 액션 아이템**으로 연결.
3. **재현성**: 새 환경에서 문서·초기화 스크립트만으로 동일 구조를 재구축.

### 핵심 개념 정리 (용어 정확성)
- **ELT (본 프로젝트의 핵심)**: Extract → Load(원본을 웨어하우스에 먼저 적재) → Transform(웨어하우스 내 dbt SQL로 변환). 원본 보존·재처리·테스트·협업에 유리.
- **ETL**: Extract → Transform → Load. 변환 로직이 파이프라인 코드에 위치. (Python 수집 단계는 최소 변환만 — 분석 지표 계산은 하지 않음)
- **Reverse ETL (선택/P2)**: 웨어하우스의 가공 데이터를 **운영 상태값을 갖는 서빙 시스템**(예: PostgreSQL 액션 큐, `pending/reviewed/…`)으로 내보낼 때만 사용하는 용어. **단순히 BI 조회용으로 Postgres에 복제하는 것은 Reverse ETL이라 부르지 않는다.** 본 MVP의 BI는 Snowflake MARTS를 직접 조회한다.

---

## 2. 아키텍처

```text
YouTube Data API
      │
      ▼
Airflow DAG (오케스트레이션)
  ├─ extract_video_ids        : channels.list → uploads playlist → 영상 ID
  ├─ extract_video_data       : videos.list 배치 (원본 payload 보존)
  ├─ validate_api_response    : Raw 구조/누락/중복 검증
  ├─ upload_raw_to_s3         : NDJSON → S3 (raw/youtube/video_stats/collected_date=…/run_id=…/)
  ├─ copy_into_snowflake      : S3 → RAW.YOUTUBE_VIDEO_STATS (COPY INTO + Audit + reconciliation)
  ├─ run_dbt_source_freshness : 수집 누락 감지
  ├─ run_dbt_build            : staging → intermediate → fct/dim → marts (+ dbt test)
  └─ finalize_pipeline_status : DAG 전체 결과 요약·종료 상태 기록(Stage 7 예정)
      │
      ▼
AWS S3 (원본 보존)  ──►  Snowflake (RAW → STAGING → INTERMEDIATE → MARTS + MONITORING)
                                        │
                                        ▼
                     BI 대시보드(= MARTS 직접 조회)  +  분석 리포트(docs/analysis.md)

[선택/P2] Snowflake mart_content_action_candidates → PostgreSQL 운영 액션 큐 → Streamlit 운영 화면 (Reverse ETL)
```

### 아키텍처 결정 근거
- **S3 = Raw Landing Zone**: API 원본(NDJSON)을 날짜·실행 파티션으로 불변 저장 → 재처리·복구·Audit.
- **Snowflake = 웨어하우스**: 원본을 RAW(VARIANT)로 적재 후 dbt로 변환(ELT). 스키마 계층: RAW/STAGING/INTERMEDIATE/MARTS/MONITORING.
- **dbt = 변환 계층**: 버전 관리·테스트·문서화. 애널리틱스 엔지니어의 핵심 도구. `dbt build`로 run+test 일괄.
- **BI = MARTS 직접 조회**: 별도 서빙 복제 없이 Snowflake 마트를 조회(기본). 도구는 Redash 우선 검토, 복잡도/일정에 따라 Streamlit 대체(추후 결정).
- **적재 방식**: 안정적인 `COPY INTO`(Storage Integration + External Stage). Snowpipe 자동 적재는 트라이얼 SNS/IAM 리스크로 "향후 개선".
- **최소 권한**: 초기 설정만 관리자 역할을 사용한다. 현재 S3→RAW 적재는 `YT_PIPELINE_ROLE`, BI 조회는 `YT_ANALYST_ROLE`을 사용한다. dbt가 STAGING/INTERMEDIATE/MARTS에 객체를 생성하려면 Stage 4에서 `YT_TRANSFORM_ROLE`을 추가하거나 `YT_PIPELINE_ROLE`에 필요한 생성 권한을 명시적으로 부여한다.
- **XCom 정책(Stage 7)**: 태스크 간에는 전체 API 응답/레코드 리스트를 전달하지 않고, 작은 메타데이터(로컬 임시 파일 경로·S3 URI·수집 건수·`pipeline_run_id`·`collected_date`·검증 요약)만 전달한다. 원본 데이터는 로컬 임시 파일·S3 객체로 넘긴다.

---

## 3. 기술 스택

| 계층 | 도구 | 역할 | 비용 |
|------|------|------|------|
| 수집 | Python + YouTube Data API | Extract | 무료 |
| 오케스트레이션 | Apache Airflow 2.9.3 (Docker, LocalExecutor) | 스케줄/의존성 | 무료 |
| 데이터 레이크 | AWS S3 | raw NDJSON 랜딩(날짜·실행 파티션) | 사용량 기반 과금(소규모 프로젝트는 소액 예상) |
| 웨어하우스 | Snowflake | RAW 적재 + 변환 대상 + Audit | 평가판 크레딧 사용(가입 시점 조건 확인, 무료 서비스로 단정하지 않음) |
| 변환(ELT) | dbt-core + dbt-snowflake (격리 venv) | staging→intermediate→marts + test | 무료 |
| BI | Redash 또는 Streamlit (Stage 9에서 결정) | 대시보드 (MARTS 직접 조회) | 오픈소스 기준 무료, Snowflake 조회 비용은 별도 |
| 리포트 | Markdown (`docs/analysis.md`) | 발견→가설→액션→KPI | 무료 |
| (P2) 운영 서빙 | Python + PostgreSQL | 액션 큐(Reverse ETL) | 무료 |

> 재현성을 위해 Python/Airflow/dbt/커넥터/Docker 이미지 버전을 고정한다. `latest` 태그 미사용.

---

## 4. 실행 모드 & 재현성

### RUN_MODE 3종
- **local_sample — 구현·검증 완료**: 외부 서비스 불필요. 샘플 NDJSON 로드 → Raw 검증 → NDJSON 재작성/재로딩 → S3 객체 키 생성 → 단위 테스트. dbt는 포함하지 않는다.
- **snowflake_sample — 예정**: Snowflake 계정만 사용하고 YouTube API/S3를 생략하여, 샘플 NDJSON을 RAW에 적재한 뒤 dbt 모델과 테스트를 검증하는 경로다.
- **cloud — 부분 검증**: S3·Snowflake Storage Integration·External Stage 연결은 확인했다. 실제 YouTube API→S3 업로드 모듈과 전체 Airflow→dbt 흐름은 Stage 7 이후 검증한다.

### 재현성 원칙
- 절대 경로/수동 설정 의존 금지, 상대 경로 사용, 타임존 정책 명시.
- `.env.example` 제공(Secret은 커밋 금지), Snowflake 초기화 SQL(`sql/01~08`) + `${VAR}` 렌더러 제공.
- 샘플 데이터(`sample_data/*.ndjson`)로 계정 없이 데이터 구조·변환 로직 확인.
- 검증 스크립트(`verify_stage3.ps1` 등) + PowerShell/Makefile 실행 경로 제공.
- 동일 실행일/동일 파일 재처리 시 중복 방지(멱등성).

### 타임존 정책
`collected_at`=UTC, `collected_date`=Asia/Seoul 업무일, `loaded_at`=UTC. Airflow logical date/실제 수집 시각/업무 날짜를 구분.

### 보안 원칙
- API Key·AWS Access Key·Snowflake 비밀번호 등 Secret 하드코딩 금지. `.env`는 `.gitignore`에 포함, `.env.example`만 커밋(placeholder).
- Airflow Connections 또는 환경변수 사용. 로그·오류 메시지에 Secret 출력 금지(오류 메시지 Secret 마스킹).
- S3 버킷은 Block Public Access 유지, IAM은 프로젝트 버킷·`raw/youtube/video_stats/` prefix로 최소 권한 제한.
- 관리자 역할(SYSADMIN/ACCOUNTADMIN)은 초기 설정 전용, 런타임은 커스텀 역할.

---

## 5. 데이터 수집 설계
- `channels.list`(uploads playlist) → `playlistItems.list`(영상 ID, 페이지네이션·lookback) → `videos.list`(50개 배치).
- 수집 범위: 최근 업로드 N개(기본 50) / 최근 M개월(기본 6), 설정값으로 조정.
- 보존 필드: 식별(video_id/channel_id/channel_title), 메타(title/description/published_at/category_id/tags/duration/live_broadcast_content), 지표(view/like/comment_count), 수집 메타데이터(collected_at/collected_date/pipeline_run_id/schema_version). `source_file`, `file_row_number`, `loaded_at`은 Snowflake 적재 시 생성하는 로드 메타데이터다.
- 누락 가능 필드(like/comment/tags/description/category)는 안전 처리. **Python 단계에서 분석 지표 계산·정수 캐스팅 금지**(타입 변환은 dbt staging).
- **콘텐츠 유형 분류**: `video / short / live / unknown` 구분(주로 dbt staging에서 파생). 단, **Shorts는 공개 API만으로 완벽 판별이 어려우므로** `duration`·`live_broadcast_content` 등에 기반한 추정 기준과 한계를 문서화하고 임의로 확정하지 않는다.

---

## 6. S3 & Snowflake RAW 설계

### S3 경로
```
s3://<bucket>/raw/youtube/video_stats/collected_date=YYYY-MM-DD/run_id=<sanitized-run-id>/video_stats.ndjson
```
- 운영 파일은 실행별 고유 키(원본 run_id 정제+해시)를 사용하고 동일 키 존재 시 덮어쓰지 않는다. NDJSON 형식이다. Stage 3 수동 스모크 테스트에서 사용한 루트 경로의 샘플 파일은 연결 검증용 예외이며, 실제 운영 경로는 위 파티션 구조를 따른다.

### RAW 테이블 (원본 보존)
```sql
RAW.YOUTUBE_VIDEO_STATS (
  PAYLOAD VARIANT, METADATA VARIANT, SOURCE_FILE STRING, FILE_ROW_NUMBER NUMBER,
  LOADED_AT TIMESTAMP_TZ, PIPELINE_RUN_ID STRING, COLLECTED_DATE DATE, SCHEMA_VERSION STRING )
```
- API 원본을 `PAYLOAD`/`METADATA` VARIANT로 보존(분석용 평탄화 금지). Storage Integration + External Stage + JSON File Format + `COPY INTO`.

### 적재 신뢰성 (Audit + reconciliation + 멱등성)
- `MONITORING.PIPELINE_RUN_AUDIT`: `AUDIT_ID`(UUID, 단일행 갱신 키), 실행 식별, 건수, S3 키, 상태(`started/success/failed/already_loaded/count_mismatch`), reconciliation 상태, 오류(Secret 마스킹).
- **reconciliation**: 수집 후 NDJSON 작성 건수(`expected_record_count`) ↔ Snowflake 적재 행 수를 비교한다(`matched/count_mismatch`). 현재 S3 객체의 실제 라인 수를 서버에서 다시 세는 방식은 아니므로, S3 객체 존재·크기 확인과 레코드 수 검증을 구분한다.
- **멱등성 2중화**: Audit 이력 `already_loaded` 사전 확인 + `COPY` load metadata(`FORCE` 미사용).

---

## 7. 데이터 모델 (dbt)

**소스**: `RAW.YOUTUBE_VIDEO_STATS` (VARIANT, 매일 스냅샷). dbt `sources` + freshness.

**Staging (`stg_`)**: `stg_youtube_video_stats` — VARIANT 파싱, 타입 캐스팅, 컬럼 표준화, 누락 필드 처리, 원본과 1:1.

**Intermediate (`int_`)**: `int_video_daily_metrics` — `LAG()`로 전일 대비 증분(`views_delta` 등), `days_since_publish`, `daily/cumulative_interaction_rate`(NULLIF로 0-division 방지, `views_delta<=0`→NULL), 품질 플래그.

**Marts (`fct_/dim_/mart_`)**:

| 모델 | 그레인 | 용도 |
|------|--------|------|
| `dim_video` | video 1행 | 영상 메타(매일 변하는 값 제외) |
| `dim_channel` | channel 1행 | 채널 메타(다중 채널 대비) |
| `fct_video_daily` | video × collected_date | 일별 스냅샷 + 증감 + 참여율 + 품질 플래그 |
| `mart_video_performance` | video 1행 | 최근 3일 조회속도, 기여도, 성과 등급 |
| `mart_channel_daily` | channel × date | 채널 일별 집계, 상위 영상 집중도 |
| `mart_content_action_candidates` (선택) | video | 규칙 기반 액션 후보(priority/reason/validation_kpi) |

**품질 테스트**: `(video_id, collected_date)` 복합키 유일(surrogate/dbt_utils), `relationships`, 범위/singular test(누적값≥0, 미래 날짜 아님), source freshness, reconciliation. > 상호작용률이 항상 0~1이라 단정하지 않고, 이상치는 삭제 대신 품질 플래그/경고로 남긴다.

---

## 8. 분석 설계 (Analytics)

**관점**: 미디어/크리에이터(MCN) 콘텐츠팀 지원. 스테이크홀더 = 채널 매니저. **7일 수집 스냅샷의 한계를 명시**(최적 요일·장기 추세·인과 단정 금지).

| # | 질문 | 지표 | 액션(검증 KPI) |
|---|------|------|----------------|
| Q1 | 지금 가장 빠르게 성장하는 영상은? | 최근 1/3일 조회 증분·속도·기여도 | 재홍보/후속 콘텐츠(발행 후 72h 조회·참여율) |
| Q2 | 가속/감속 중인 영상은? | 조회 증분 변화·이동평균 | 상승 모니터링/하락 원인 점검 |
| Q3 | 성장이 소수 영상에 집중되나? | 상위 3개/20% 기여율 | 포맷 편중 점검/포트폴리오 다양화 |
| Q4 | 조회와 상호작용은 함께 움직이나? | 조회·좋아요·댓글 증분, 참여율 | 참여 유도 실험 |
| Q5 | 파이프라인 데이터는 신뢰 가능한가? | freshness·건수·중복·음수 delta·dbt test | 누락 재수집/특정일 재처리 |

**결과물**: (1) 대시보드(Overview/Video Performance/Trend/Data Quality), (2) `docs/analysis.md`(Finding→Evidence→Hypothesis→Action→KPI→Limitation), (3) 방법론·한계 섹션.

---

## 9. 구현 범위 (P0 / P1 / P2)

- **P0(필수)**: 수집·S3 원본·RAW 적재·dbt(staging/int/fct/marts)·품질 테스트·freshness·일별 증분·대시보드·분석 리포트·README·멱등성·Audit·재현성·샘플 실행·Python 단위 테스트·스모크 테스트·Runbook.
- **P1(가능하면)**: 데이터 사전·dbt docs·액션 후보 마트·데이터 품질 대시보드·Snowflake Sample Mode·추가 운영 검증.
- **P2(여유 시)**: PostgreSQL 운영 액션 큐·Streamlit 운영 화면·Reverse ETL·GitHub Actions·Slack 알림·Snowpipe·CI/CD.

> P2 때문에 P0가 미완성되지 않도록 한다.

---

## 9.5 현재 확인된 Cloud 검증 범위

### 인프라·연결 (확인 완료)
- AWS S3 비공개 버킷과 raw prefix 준비
- Snowflake 데이터베이스·스키마·웨어하우스·역할 생성
- Storage Integration 생성 및 `DESC INTEGRATION` 값 확인
- AWS IAM 최소 권한 정책·역할·Trust Policy 연결
- External Stage 생성 및 `LIST @stage`에서 샘플 파일 확인
- Snowflake Python Connector 인증·접속 성공
- RAW 및 MONITORING 테이블 생성
- Docker Python 3.11 검증 환경에서 단위 테스트 79개와 Stage 3 오프라인 검증 통과

### 실제 적재·멱등성 (2026-07-23 확인 완료)
- Loader 실제 `COPY INTO` 실행 결과 `status=success`, `loaded_count=6`, `reconciliation_status=matched`
- `RAW.YOUTUBE_VIDEO_STATS` 6행 적재(payload·metadata·collected_date 정상)
- `MONITORING.PIPELINE_RUN_AUDIT` 기록: `AUDIT_ID` 존재, `status=success`, `reconciliation_status=matched`, `loaded_count=6`
- 동일 파일 재실행 시 `already_loaded` 반환, RAW 행 수 6행 유지(중복 없음)

> 위 실제 적재/멱등성 결과는 Stage 3 수동 스모크 테스트 경로(`scripts/cloud_copy_smoke.py`)로 검증했다.
> 실제 YouTube API→S3 업로드와 전체 Airflow→dbt 흐름은 Stage 7 통합 후 별도 cloud smoke test로 검증한다.

---

## 10. 실행 단계 & 진행 현황

| Stage | 내용 | 상태 |
|-------|------|------|
| 1 | 환경·의존성(Airflow 2.9.3+constraints, dbt 격리 venv, .env, 실행 스크립트) | ✅ 완료·검증 |
| 2 | YouTube 수집(uploads playlist)→NDJSON, 검증, 60 단위테스트, Local Sample, S3 업로드 모듈 | 🟡 코드·로컬 검증 완료 / 실제 YouTube API·S3 업로드 모듈 검증 대기 |
| 3 | S3→Snowflake RAW(COPY INTO)·초기화 SQL·Audit·reconciliation·Runbook, 79 테스트 | ✅ 완료·클라우드 검증 (실제 COPY `success`·RAW 6행·Audit `success`·재실행 `already_loaded` 확인) |
| 4 | dbt staging | ⏳ 예정 |
| 5 | dbt intermediate + fct/dim | ⏳ 예정 |
| 6 | dbt marts + 품질 테스트 + freshness | ⏳ 예정 |
| 7 | Airflow DAG 통합(새 DAG 별도 이름, legacy 보존) | ⏳ 예정 |
| 8 | Snowflake Sample Mode 및 end-to-end 샘플 실행 경로(Local Sample은 Stage 2 완료) | ⏳ 예정 |
| 9 | BI 대시보드(Redash/Streamlit 결정) | ⏳ 예정 |
| 10 | 문서화(README, architecture.md, data_model.md, analysis.md, runbook, data_dictionary) | ⏳ 예정 |

> 각 Stage는 코드 작성 → 로컬(mock/venv) 검증 → (클라우드 필요 시)사용자 실제 검증 → Git 체크포인트 순으로 진행. 기존 PostgreSQL 적재 DAG·`db.py`·`init_dwh.sql`는 신규 흐름(YouTube→S3→Snowflake→dbt) 검증 완료 전까지 보존.

---

## 11. 운영 성공 기준
- 매일 1회 실행하고, 목표 실행 시각과 freshness SLA를 README에 수치로 명시한다.
- 수집 레코드 수 = NDJSON 작성 레코드 수 = Snowflake RAW 적재 행 수이며, S3 객체 존재와 경로를 별도로 확인한다.
- `(video_id, collected_date)` 중복은 0건이어야 한다.
- 동일 S3 객체 재실행 시 RAW 행 수가 늘지 않고 `already_loaded` 또는 동등한 멱등 결과를 반환해야 한다.
- 필수 dbt test와 source freshness 검사를 통과해야 한다.
- 실행 ID·S3 객체 키·적재 건수·Audit 상태를 추적할 수 있어야 한다.
- 분석 결과는 Finding과 검증 가능한 Action을 각각 3개 이상 제시한다.
- 새 환경에서 README와 초기화 스크립트만으로 동일 구조를 재현할 수 있어야 한다.

## 12. 리스크
| 리스크 | 대응 |
|--------|------|
| 클라우드 연동(Storage Integration/IAM Trust) | AWS IAM·Trust Policy·Storage Integration·`LIST @stage`까지 확인. 연결 절차를 Runbook으로 유지하고 실제 `COPY INTO`·재적재 결과를 검증 로그로 남긴다. |
| Snowflake 평가판 만료·크레딧 소진 | 프로젝트 기간 내 완료하고 SQL·스크린샷·샘플 결과를 확보한다. 평가판 조건은 가입 시점 기준으로 기록한다. |
| 7일 스냅샷 표본 한계 | 방법론·한계에 명시하고 업로드 요일·장기 추세·인과관계를 단정하지 않는다. |
| dbt 권한 부족 | Stage 4 전에 변환 전용 역할을 추가하거나 STAGING/INTERMEDIATE/MARTS의 USAGE·CREATE TABLE·CREATE VIEW 권한을 런타임 역할에 명시적으로 부여한다. |
| 실제 YouTube API·S3 업로드 미검증 | Local Sample과 모듈 테스트 결과를 실제 Cloud Mode 완료로 표현하지 않고, Stage 7 통합 후 별도 cloud smoke test를 수행한다. |
