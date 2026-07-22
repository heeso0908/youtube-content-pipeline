import pytest

from src.config import (
    ConfigError,
    load_settings,
    normalize_prefix,
    parse_channel_ids,
)

_ENV_VARS = [
    "RUN_MODE",
    "YOUTUBE_API_KEY",
    "YOUTUBE_CHANNEL_IDS",
    "YOUTUBE_MAX_VIDEOS",
    "YOUTUBE_LOOKBACK_MONTHS",
    "AWS_REGION",
    "S3_BUCKET",
    "S3_RAW_PREFIX",
]


@pytest.fixture
def clean_env(monkeypatch):
    for var in _ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


# ── parse_channel_ids / normalize_prefix ─────────────────────

def test_parse_channel_ids_dedup_and_strip():
    assert parse_channel_ids(" UC1 , UC2 ,UC1, ,UC3") == ["UC1", "UC2", "UC3"]


def test_parse_channel_ids_empty():
    assert parse_channel_ids("") == []
    assert parse_channel_ids(None) == []


def test_normalize_prefix():
    assert normalize_prefix("/raw/youtube/") == "raw/youtube"
    assert normalize_prefix(None) == ""


# ── load_settings ────────────────────────────────────────────

def test_local_sample_runs_without_secrets(clean_env):
    clean_env.setenv("RUN_MODE", "local_sample")
    settings = load_settings()
    assert settings.run_mode == "local_sample"
    assert settings.max_videos == 50
    assert settings.lookback_months == 6


def test_cloud_missing_api_key_raises(clean_env):
    clean_env.setenv("RUN_MODE", "cloud")
    clean_env.setenv("YOUTUBE_CHANNEL_IDS", "UC1")
    clean_env.setenv("AWS_REGION", "ap-northeast-2")
    clean_env.setenv("S3_BUCKET", "b")
    clean_env.setenv("S3_RAW_PREFIX", "raw")
    with pytest.raises(ConfigError) as exc:
        load_settings()
    assert "YOUTUBE_API_KEY" in str(exc.value)


def test_cloud_missing_bucket_raises(clean_env):
    clean_env.setenv("RUN_MODE", "cloud")
    clean_env.setenv("YOUTUBE_API_KEY", "k")
    clean_env.setenv("YOUTUBE_CHANNEL_IDS", "UC1")
    clean_env.setenv("AWS_REGION", "ap-northeast-2")
    clean_env.setenv("S3_RAW_PREFIX", "raw")
    with pytest.raises(ConfigError) as exc:
        load_settings()
    assert "S3_BUCKET" in str(exc.value)


def test_cloud_full_env_ok(clean_env):
    clean_env.setenv("RUN_MODE", "cloud")
    clean_env.setenv("YOUTUBE_API_KEY", "k")
    clean_env.setenv("YOUTUBE_CHANNEL_IDS", "UC1,UC2")
    clean_env.setenv("AWS_REGION", "ap-northeast-2")
    clean_env.setenv("S3_BUCKET", "b")
    clean_env.setenv("S3_RAW_PREFIX", "/raw/youtube/")
    settings = load_settings()
    assert settings.channel_ids == ["UC1", "UC2"]
    assert settings.s3_raw_prefix == "raw/youtube"


def test_invalid_max_videos_raises(clean_env):
    clean_env.setenv("RUN_MODE", "local_sample")
    clean_env.setenv("YOUTUBE_MAX_VIDEOS", "0")
    with pytest.raises(ConfigError):
        load_settings()


def test_invalid_max_videos_non_int_raises(clean_env):
    clean_env.setenv("RUN_MODE", "local_sample")
    clean_env.setenv("YOUTUBE_MAX_VIDEOS", "abc")
    with pytest.raises(ConfigError):
        load_settings()


def test_invalid_lookback_negative_raises(clean_env):
    clean_env.setenv("RUN_MODE", "local_sample")
    clean_env.setenv("YOUTUBE_LOOKBACK_MONTHS", "-1")
    with pytest.raises(ConfigError):
        load_settings()
