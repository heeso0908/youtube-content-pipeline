from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from src.storage import s3_client


# ── build_s3_object_key ──────────────────────────────────────

def test_object_key_format_and_sanitized_run_id():
    key = s3_client.build_s3_object_key(
        "raw/youtube/video_stats",
        "2026-07-23",
        "scheduled__2026-07-23T00:00:00+00:00",
        "video_stats.ndjson",
    )
    assert key.startswith("raw/youtube/video_stats/collected_date=2026-07-23/run_id=")
    assert key.endswith("/video_stats.ndjson")
    assert "\\" not in key
    assert ":" not in key
    assert "+" not in key


def test_object_key_normalizes_prefix_slashes():
    key = s3_client.build_s3_object_key(
        "/raw/youtube/", "2026-07-23", "run", "f.ndjson"
    )
    assert key.startswith("raw/youtube/collected_date=")
    assert not key.startswith("/")


def test_object_key_includes_hash_suffix():
    key = s3_client.build_s3_object_key("p", "2026-07-23", "scheduled__x", "f.ndjson")
    run_part = [seg for seg in key.split("/") if seg.startswith("run_id=")][0]
    # run_id=<base>_<hash8>
    assert run_part.split("_")[-1].isalnum()
    assert len(run_part.split("_")[-1]) == 8


# ── upload_file ──────────────────────────────────────────────

def _make_file(tmp_path, content=b"data"):
    p = tmp_path / "video_stats.ndjson"
    p.write_bytes(content)
    return p


def test_upload_missing_file_raises(tmp_path):
    with pytest.raises(ValueError):
        s3_client.upload_file(tmp_path / "nope.ndjson", "bucket", "key", client=MagicMock())


def test_upload_empty_file_raises(tmp_path):
    empty = _make_file(tmp_path, b"")
    with pytest.raises(ValueError):
        s3_client.upload_file(empty, "bucket", "key", client=MagicMock())


def test_upload_backslash_key_raises(tmp_path):
    f = _make_file(tmp_path)
    with pytest.raises(ValueError):
        s3_client.upload_file(f, "bucket", "bad\\key", client=MagicMock())


def test_upload_conflict_when_object_exists(tmp_path):
    f = _make_file(tmp_path)
    client = MagicMock()
    client.head_object.return_value = {}  # 존재
    with pytest.raises(s3_client.S3ObjectExistsError):
        s3_client.upload_file(f, "bucket", "key", client=client)
    client.upload_file.assert_not_called()


def test_upload_succeeds_when_absent(tmp_path):
    f = _make_file(tmp_path)
    client = MagicMock()
    client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404"}}, "HeadObject"
    )
    uri = s3_client.upload_file(f, "my-bucket", "raw/f.ndjson", client=client)
    assert uri == "s3://my-bucket/raw/f.ndjson"
    client.upload_file.assert_called_once_with(str(f), "my-bucket", "raw/f.ndjson")


def test_upload_error_wrapped(tmp_path):
    f = _make_file(tmp_path)
    client = MagicMock()
    client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404"}}, "HeadObject"
    )
    client.upload_file.side_effect = RuntimeError("boom")
    with pytest.raises(s3_client.S3UploadError):
        s3_client.upload_file(f, "bucket", "key", client=client)
