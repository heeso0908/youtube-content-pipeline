"""환경변수 로딩 및 검증 (단일 관리).

환경변수 검증 로직이 여러 파일에 중복되지 않도록 이 모듈에서만 처리한다.
필수 값이 없을 때 모호한 KeyError 대신 명확한 ConfigError 를 발생시킨다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

# Raw 레코드 스키마 버전 (코드 곳곳에 하드코딩하지 않고 여기서 관리)
RAW_SCHEMA_VERSION = os.getenv("RAW_SCHEMA_VERSION", "1.0")
DEFAULT_LOCAL_RAW_DIR = os.getenv("LOCAL_RAW_DATA_DIR", "data/raw")

VALID_RUN_MODES = ("local_sample", "snowflake_sample", "cloud")


class ConfigError(Exception):
    """설정/환경변수 오류."""


def get_run_mode() -> str:
    mode = os.getenv("RUN_MODE", "local_sample").strip()
    if mode not in VALID_RUN_MODES:
        raise ConfigError(
            f"RUN_MODE='{mode}' is invalid. Expected one of: {', '.join(VALID_RUN_MODES)}"
        )
    return mode


def parse_channel_ids(raw: str | None) -> list[str]:
    """쉼표 구분 채널 ID 파싱: 공백 제거, 빈 값 제거, 순서 유지 중복 제거."""
    if not raw:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for part in raw.split(","):
        cid = part.strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        result.append(cid)
    return result


def get_positive_int(name: str, default: int) -> int:
    """양의 정수 환경변수. 값이 없으면 default. 잘못된 값이면 ConfigError."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        value = default
    else:
        try:
            value = int(raw.strip())
        except ValueError as exc:
            raise ConfigError(f"{name} must be an integer, got '{raw}'") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be a positive integer, got {value}")
    return value


def get_nonneg_int(name: str, default: int) -> int:
    """0 이상 정수 환경변수. 값이 없으면 default. 잘못된 값이면 ConfigError."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        value = default
    else:
        try:
            value = int(raw.strip())
        except ValueError as exc:
            raise ConfigError(f"{name} must be an integer, got '{raw}'") from exc
    if value < 0:
        raise ConfigError(f"{name} must be >= 0, got {value}")
    return value


def normalize_prefix(prefix: str | None) -> str:
    """S3 prefix 앞뒤 슬래시를 일관되게 제거."""
    if not prefix:
        return ""
    return prefix.strip().strip("/")


@dataclass
class Settings:
    run_mode: str
    youtube_api_key: str | None
    channel_ids: list[str] = field(default_factory=list)
    max_videos: int = 50
    lookback_months: int = 6
    aws_region: str | None = None
    s3_bucket: str | None = None
    s3_raw_prefix: str = ""
    local_raw_dir: str = DEFAULT_LOCAL_RAW_DIR
    schema_version: str = RAW_SCHEMA_VERSION


def load_settings(run_mode: str | None = None) -> Settings:
    """환경변수에서 Settings 를 구성하고 모드별 필수 값을 검증."""
    mode = run_mode or get_run_mode()

    settings = Settings(
        run_mode=mode,
        youtube_api_key=os.getenv("YOUTUBE_API_KEY") or None,
        channel_ids=parse_channel_ids(os.getenv("YOUTUBE_CHANNEL_IDS")),
        max_videos=get_positive_int("YOUTUBE_MAX_VIDEOS", 50),
        lookback_months=get_nonneg_int("YOUTUBE_LOOKBACK_MONTHS", 6),
        aws_region=os.getenv("AWS_REGION") or None,
        s3_bucket=os.getenv("S3_BUCKET") or None,
        s3_raw_prefix=normalize_prefix(os.getenv("S3_RAW_PREFIX")),
        local_raw_dir=os.getenv("LOCAL_RAW_DATA_DIR", DEFAULT_LOCAL_RAW_DIR),
        schema_version=RAW_SCHEMA_VERSION,
    )

    if mode == "cloud":
        missing: list[str] = []
        if not settings.youtube_api_key:
            missing.append("YOUTUBE_API_KEY")
        if not settings.channel_ids:
            missing.append("YOUTUBE_CHANNEL_IDS")
        if not settings.aws_region:
            missing.append("AWS_REGION")
        if not settings.s3_bucket:
            missing.append("S3_BUCKET")
        if not settings.s3_raw_prefix:
            missing.append("S3_RAW_PREFIX")
        if missing:
            raise ConfigError(
                "RUN_MODE=cloud requires the following environment variables: "
                + ", ".join(missing)
            )

    return settings
