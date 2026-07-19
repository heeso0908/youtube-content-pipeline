# YouTube 콘텐츠 성과 데이터 파이프라인

Apache Airflow를 활용해 YouTube 채널의 최근 영상 성과 지표인
조회수·좋아요·댓글 수를 수집하고 PostgreSQL에 적재하는 개인 프로젝트입니다.

데이터 수집부터 중복 방지, 적재, 품질 검증, 분석용 데이터 생성까지
반복 가능한 데이터 파이프라인을 구축하는 것을 목표로 합니다.

## 프로젝트 목적

- 채널·영상 데이터의 수집 및 적재 과정을 자동화합니다.
- 데이터 중복과 최신성을 관리할 수 있는 파이프라인 구조를 학습합니다.
- 분석가가 안정적으로 활용할 수 있는 데이터 제공 환경을 구축합니다.

## 아키텍처

```text
YouTube Data API
  → Airflow DAG
      ├─ extract_video_data
      └─ load_to_postgres
  → PostgreSQL
  → 향후 데이터 품질 검증 및 분석용 마트 생성
  → Streamlit 대시보드
```

## 현재 구현 범위

**2026-07-19 기준**

- [x] Docker Compose 기반 Airflow 실행
- [x] LocalExecutor와 별도 DWH PostgreSQL 구성
- [x] `youtube_pipeline` DAG 구현
- [x] YouTube Data API를 통한 채널별 최근 영상 데이터 수집
- [x] 조회수·좋아요·댓글 수 및 수집 일자 적재
- [x] `video_id + collected_date` 기준 PostgreSQL upsert
- [ ] 결측치·중복 키·수집 누락 검증 태스크 추가
- [ ] 일별 조회수 증감 및 참여율 분석 마트 생성
- [ ] Streamlit 대시보드 연동

## 데이터 적재 기준

영상별 성과 변화를 날짜 단위로 확인할 수 있도록 다음 값을 기준으로 저장합니다.

- 영상 식별자: `video_id`
- 수집 기준일: `collected_date`
- 주요 지표: `view_count`, `like_count`, `comment_count`

동일한 영상과 수집 일자가 다시 입력될 경우 중복 행을 추가하지 않고,  
기존 데이터를 갱신하도록 **upsert 방식**으로 구현했습니다.

## 실행 방법

1. `.env.example` 파일을 복사해 `.env` 파일을 생성합니다.
2. `YOUTUBE_API_KEY`와 `YOUTUBE_CHANNEL_IDS`를 입력합니다.
3. 다음 명령어로 컨테이너를 실행합니다.

```bash
docker compose up -d --build
```

4. 브라우저에서 `http://localhost:8080`에 접속합니다.
5. Airflow 계정 `admin / admin`으로 로그인합니다.
6. `youtube_pipeline` DAG의 pause를 해제하고 실행합니다.

## 기술 스택

`Python` · `SQL` · `Apache Airflow` · `PostgreSQL` · `Docker` · `YouTube Data API`

## 향후 개선 계획

- Airflow 스케줄을 활용한 일별 자동 수집
- API 응답 누락 및 비정상 데이터 검증
- 태스크 실패 시 재시도 및 알림 구성
- 채널·영상별 일간 성과 분석 마트 구축
- Streamlit 기반 콘텐츠 성과 대시보드 연동
