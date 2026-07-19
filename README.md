# 유튜브 콘텐츠 성과 데이터 파이프라인

Airflow 기반으로 YouTube 채널의 최근 영상 성과 지표(조회수·좋아요·댓글)를 매일 수집해
PostgreSQL에 적재하는 개인 프로젝트입니다.

## 목적

- 샌드박스네트워크 데이터 엔지니어/분석가 직무가 요구하는 "멀티플랫폼 채널·영상 데이터 수집,
  데이터 신뢰성·신선도 관리" 역량을 직접 경험해보기 위한 프로젝트입니다.
- 분석가가 신뢰할 수 있는 데이터를 안정적으로 공급하는 파이프라인 구조를 이해하는 것이 목표입니다.

## 아키텍처

```
YouTube Data API
  → Airflow DAG (extract_video_data)
  → PostgreSQL upsert (load_to_postgres)
  → (예정) 결측/중복 검증, 성과 마트, Streamlit 대시보드
```

## 진행 상태 (2026-07-19 기준)

- [x] Docker Compose로 Airflow 실행 (LocalExecutor + 별도 DWH PostgreSQL)
- [x] `youtube_pipeline` DAG 구성: `extract_video_data` → `load_to_postgres`
- [x] YouTube Data API로 채널별 최근 영상 조회수/좋아요/댓글 수집
- [x] `video_id + collected_date` 기준 upsert
- [ ] 결측치/중복 키/수집 누락 검증 태스크
- [ ] 일별 성과 마트(조회수 증감, 참여율) 생성
- [ ] Streamlit 대시보드 연동

## 실행 방법

1. `.env.example`을 `.env`로 복사하고 `YOUTUBE_API_KEY`, `YOUTUBE_CHANNEL_IDS`를 채웁니다.
2. `docker compose up -d --build`
3. http://localhost:8080 접속 (admin / admin)
4. `youtube_pipeline` DAG의 pause를 해제하고 수동 트리거

## 기술 스택

Python · SQL · Apache Airflow · PostgreSQL · Docker · YouTube Data API
