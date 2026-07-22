# YouTube 콘텐츠 성과 애널리틱스 ELT 파이프라인 — 기획안

- **작성일**: 2026-07-22
- **목표 직무**: 애널리틱스 엔지니어 (Analytics Engineer)
- **기간**: 약 7일, 하루 3~4시간 (총 ~25시간)
- **한 줄 요약**: 기존 Airflow→PostgreSQL ETL을 **S3(데이터 레이크) → Snowflake(웨어하우스) → dbt(ELT 변환) → Redash(BI)** 기반의 모던 데이터 스택으로 재구축하고, 그 위에서 콘텐츠 성과 분석·액션아이템 도출까지 수행한다.

---

## 1. 배경과 목표

### 현재 상태 (as-is)
- YouTube Data API → Airflow DAG(`extract → load`) → PostgreSQL DWH `raw_video_stats`
- `video_id + collected_date` 기준 upsert, Docker Compose 로컬 환경
- 변환 로직이 파이프라인 코드 내부에 있는 **ETL** 구조
- 데이터 품질 검증, 분석 마트, 대시보드는 미구현

### 목표 (to-be)
1. **엔지니어링**: 실무 표준 모던 데이터 스택(S3·Snowflake·Airflow·dbt)으로 재구축하여 "클라우드 데이터 파이프라인을 직접 구축했다"고 말할 수 있게 한다.
2. **분석(ELT 위의 Analytics)**: 웨어하우스에 적재된 데이터를 dbt로 변환해 지표를 만들고, 그 위에서 인사이트를 도출해 **액션 아이템**으로 연결한다.
3. **포지셔닝**: 애널리틱스 엔지니어로서 "신뢰할 수 있는 데이터 기반(엔지니어링) + 그 위의 의사결정 지원(분석)"을 한 프로젝트로 증명한다.

### ETL vs ELT 개념 정리 (설계 근거)
- **ETL**: Extract → Transform(적재 전 변환) → Load. 변환 로직이 파이프라인 코드에 있음 (현재 구조).
- **ELT**: Extract → Load(원본을 웨어하우스에 먼저 적재) → Transform(웨어하우스 내 SQL로 변환). Snowflake + dbt가 표준 조합.
- **그 위의 Analytics**: 변환된 마트를 해석해 인사이트·액션아이템으로 연결하는 활동. (사용자가 처음 "ELT"로 지칭했던 부분이 정확히는 이 Analytics 영역)

---

## 2. 아키텍처

```text
YouTube Data API
  │
  ▼
Airflow DAG (오케스트레이션)
  ├─ extract_video_data      : API 수집
  ├─ upload_to_s3            : raw JSON → S3 (raw/dt=YYYY-MM-DD/)
  ├─ copy_into_snowflake     : S3 → Snowflake RAW (COPY INTO, External Stage)
  ├─ dbt_run                 : staging → intermediate → marts
  └─ dbt_test                : 데이터 품질 검증 (실패 시 파이프라인 중단)
  │
  ▼
AWS S3 (데이터 레이크 / 랜딩)  ──►  Snowflake (웨어하우스)
                                      RAW → dbt 변환 → MARTS
                                        │
                                        ▼
                                   Redash (BI 대시보드)  +  분석 리포트(docs/analysis.md)
```

### 접근법 결정 근거
- **채택(A): 풀 모던 데이터 스택.** S3=랜딩, Snowflake=웨어하우스, dbt=변환, Airflow=오케스트레이션. 각 도구가 실무의 제 역할을 수행 → 서사가 명확.
- **기각(B): Snowpipe 자동 적재.** 트라이얼에서 SNS/IAM 연동 리스크가 커서 25시간 예산에 부적합. → "향후 개선"으로.
- **기각(C): S3 생략 직접 적재.** AWS 활용도가 사라져 목표와 불일치.
- **로딩 방식**: 안정적인 `COPY INTO` (External Stage) 채택. Snowpipe는 향후 개선.

---

## 3. 기술 스택

| 계층 | 도구 | 역할 | 비용 |
|------|------|------|------|
| 수집 | Python + YouTube Data API | Extract | 무료 |
| 오케스트레이션 | Apache Airflow (Docker) | 스케줄/의존성 | 무료 |
| 데이터 레이크 | AWS S3 | raw JSON 랜딩(날짜 파티션) | 프리티어 |
| 웨어하우스 | Snowflake | RAW 적재 + 변환 대상 | 30일 트라이얼($400 크레딧) |
| 변환(ELT) | dbt (dbt-snowflake) | staging→intermediate→marts + test | 무료(dbt-core) |
| BI | Redash (Docker) | 대시보드 | 무료 (타겟 회사 스택과 동일) |
| 리포트 | Markdown (`docs/analysis.md`) | 발견→액션아이템 | 무료 |

> **Redash 선택 사유**: 지원 대상 회사가 Redash를 사용. "타겟 회사와 동일한 스택으로 구성"이 즉시 투입 어필의 핵심. SQL 쿼리 기반이라 Snowflake 마트 직접 조회 방식이 애널리틱스 엔지니어 서사와 잘 부합. 자체 구동에 Postgres+Redis 컨테이너가 추가로 필요함(Day 6에 반영).

---

## 4. 데이터 모델 (dbt)

**소스**: `RAW.raw_video_stats` (S3에서 COPY INTO, 매일 스냅샷, `video_id + collected_date`)

### 4.1 계층 구조

**Staging (`stg_`)**
- `stg_video_stats`: 타입 캐스팅, 컬럼 표준화, `published_at` 타임존 정리 (1:1 with raw)
- dbt `sources` 정의 + **freshness** 체크 (수집 누락 감지)

**Intermediate (`int_`)**
- `int_video_daily_metrics` — **핵심 모델**. 윈도우 함수 `LAG()`로 전일 대비 증분 계산
  - `views_delta`, `likes_delta`, `comments_delta` (일별 순증)
  - `days_since_publish` (발행 후 경과일)
  - `engagement_rate` = (likes + comments) / views

**Marts (`fct_`, `dim_`, `mart_`)**

| 모델 | 그레인 | 용도 |
|------|--------|------|
| `dim_video` | video 1행 | 영상 메타(제목, 발행일, 채널, 영상 나이) |
| `dim_channel` | channel 1행 | 채널 메타 |
| `fct_video_daily` | video × date | 일별 스냅샷 + 증감 + 참여율 (시계열 팩트) |
| `mart_video_performance` | video 1행 | 영상별 롤업: 7일 조회속도, 누적 참여율, 성과 등급 |
| `mart_channel_daily` | channel × date | 채널 일별 집계: 총 조회 순증, 신규 영상 수, 채널 참여율 |

> 마트 구성/지표는 파이프라인 완성 후 반복 개선하며 조정한다(실무 순서).

### 4.2 데이터 품질 검증 (dbt tests)
- `unique` / `not_null`: `fct_video_daily`의 `(video_id, collected_date)`, PK 컬럼
- `relationships`: `fct_video_daily.video_id` → `dim_video.video_id`
- 커스텀/`accepted_values`: `view_count >= 0`, `engagement_rate BETWEEN 0 AND 1`
- **source freshness**: 오늘자 스냅샷 누락 시 경고 → "수집 누락 검증" 요구사항 충족

### 4.3 어필 포인트
- 스냅샷 + `LAG` 증분 계산으로 "조회수"가 아닌 "속도/추세" 지표를 생성
- star schema(fct/dim) + metrics(참여율·velocity) 계층 분리
- dbt test로 파이프라인 신뢰성 보증 → "분석가가 믿고 쓸 데이터"

---

## 5. 분석 설계 (Analytics)

**관점**: 미디어/크리에이터(MCN) 회사 콘텐츠팀을 지원하는 애널리틱스 엔지니어. 스테이크홀더 = 채널 매니저.

### 핵심 분석 질문 4가지

| # | 질문 | 사용 지표 | 액션 아이템 예시 |
|---|------|-----------|-----------------|
| Q1 | 어떤 영상이 성장 동력/저성과인가? | `mart_video_performance` 7일 조회속도, 성과 등급 | 상위 20% 영상의 주제·형식을 다음 분기 비중으로 확대 |
| Q2 | 참여율은 발행 후 어떻게 감쇠하는가? | `days_since_publish` × `engagement_rate` 곡선 | 참여율 급감 시점 전에 커뮤니티/알림 푸시 집중 |
| Q3 | 업로드 타이밍·주기가 초기 성과에 영향을 주는가? | 발행 요일/주기 × 초기 3일 조회속도 | 초기 속도 높은 요일로 발행일 고정 |
| Q4 | 채널은 가속 중인가 감속 중인가? | `mart_channel_daily` 일별 총 조회 순증 추세 | 순증 하락 추세 시 신규 포맷 실험 |

### 결과물
1. **Redash 대시보드**: Q1~Q4 대응 차트 + 채널 개요
2. **분석 리포트 (`docs/analysis.md`)**: 각 질문 → 발견(Finding) → 근거(지표/차트) → **액션 아이템** 구조
3. **방법론과 한계 섹션**: 1주일 수집이라 표본이 작음을 명시하고, 규모 확대 시 통계적 유의성 검증을 추가하겠다고 서술 (실무 감각 어필)

---

## 6. 1주일 태스크 분해 (하루 3~4시간)

### Day 1 — 클라우드 기반 세팅 (인프라)
- AWS 계정/S3 버킷 생성, IAM 사용자 + 액세스 키 발급
- Snowflake 트라이얼 가입, RAW DB/스키마/웨어하우스 생성
- Snowflake ↔ S3 External Stage 연결(Storage Integration) + 연결 테스트
- **✅ DoD**: S3에 테스트 파일 업로드 → Snowflake `LIST @stage` 확인

### Day 2 — Extract → S3 적재 (Airflow)
- 기존 DAG 리팩터링: `load_to_postgres` 제거, `upload_to_s3` 추가
- 수집 결과 JSON을 S3 `raw/dt=YYYY-MM-DD/` 경로로 업로드 (boto3)
- **✅ DoD**: DAG 실행 → S3에 날짜 파티션으로 적재 확인

### Day 3 — S3 → Snowflake 적재 (COPY INTO)
- Airflow 태스크 `copy_into_snowflake` 추가
- `RAW.raw_video_stats`에 `COPY INTO` (멱등성: 파일명/dt 기준 중복 방지)
- **✅ DoD**: extract→S3→Snowflake RAW end-to-end DAG 성공

### Day 4 — dbt 변환 계층 (핵심)
- dbt 프로젝트 초기화(dbt-snowflake), sources 정의
- `stg_video_stats` → `int_video_daily_metrics`(LAG) → `fct_video_daily`, `dim_video`
- Airflow에 `dbt_run` 태스크 연결
- **✅ DoD**: `dbt run` 성공, fct/dim 테이블 생성

### Day 5 — 마트 + 데이터 품질 (dbt test)
- `mart_video_performance`, `mart_channel_daily` 구현
- dbt tests(unique/not_null/relationships/custom) + source freshness
- Airflow에 `dbt_test` 태스크 연결 (실패 시 파이프라인 중단)
- **✅ DoD**: `dbt test` 전부 통과, 전체 DAG 그린

### Day 6 — Redash 대시보드
- Redash Docker Compose 추가(Postgres+Redis 포함), Snowflake 커넥션 연결
- Q1~Q4 대응 쿼리 작성 → 시각화 → 대시보드 1개 조립
- **✅ DoD**: 4개 차트가 담긴 Redash 대시보드

### Day 7 — 분석 리포트 + 문서화 마무리
- `docs/analysis.md`: 질문→발견→근거→액션아이템 + 한계 섹션
- README 전면 개편(새 아키텍처 다이어그램·스택·실행법), 대시보드 스크린샷
- **✅ DoD**: 포트폴리오 제출 가능한 완성 리포지토리

---

## 7. 범위 방어 (YAGNI) — "향후 개선"으로 명시

이번 1주일 범위에서 **제외**하고 리포트의 "향후 개선"에 명시:
- Snowpipe 자동 적재 (SNS 이벤트 기반)
- CI/CD (dbt Cloud 또는 GitHub Actions)
- 실패 알림 (Slack)
- SCD(Slowly Changing Dimension) 스냅샷 이력 관리
- 통계적 유의성 검증 (표본 확대 후)

## 8. 리스크

| 리스크 | 대응 |
|--------|------|
| Day 1 클라우드 연동(Storage Integration/IAM)이 가장 까다로움 | 막히면 Day 7 버퍼 활용, 로컬 임시 대안 확보 |
| Snowflake 트라이얼 30일 만료 | 프로젝트 기간 내 완료, 만료 전 스크린샷/산출물 확보 |
| Redash 컨테이너 리소스 부담 | 로컬 리소스 확인, 필요 시 대시보드만 별도 실행 |
```
