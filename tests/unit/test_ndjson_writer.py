import json

import pytest

from src.storage.ndjson_writer import NDJSONWriteError, read_ndjson, write_ndjson


def test_write_read_roundtrip(tmp_path):
    records = [{"a": 1}, {"a": 2}, {"a": 3}]
    out = tmp_path / "nested" / "video_stats.ndjson"
    write_ndjson(records, out)
    assert read_ndjson(out) == records


def test_one_record_per_line(tmp_path):
    records = [{"a": 1}, {"a": 2}]
    out = tmp_path / "video_stats.ndjson"
    write_ndjson(records, out)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0]) == {"a": 1}


def test_korean_preserved(tmp_path):
    out = tmp_path / "video_stats.ndjson"
    write_ndjson([{"title": "한글 제목"}], out)
    content = out.read_text(encoding="utf-8")
    assert "한글 제목" in content  # ensure_ascii=False


def test_parent_dirs_created(tmp_path):
    out = tmp_path / "a" / "b" / "c" / "video_stats.ndjson"
    write_ndjson([{"x": 1}], out)
    assert out.exists()


def test_no_tmp_file_left_after_success(tmp_path):
    out = tmp_path / "video_stats.ndjson"
    write_ndjson([{"x": 1}], out)
    assert not (tmp_path / "video_stats.ndjson.tmp").exists()


def test_empty_records_raises(tmp_path):
    with pytest.raises(NDJSONWriteError):
        write_ndjson([], tmp_path / "video_stats.ndjson")


def test_serialization_error_leaves_no_final_file(tmp_path):
    out = tmp_path / "video_stats.ndjson"
    with pytest.raises(NDJSONWriteError):
        write_ndjson([{"bad": {1, 2, 3}}], out)  # set → 직렬화 불가
    assert not out.exists()
    assert not (tmp_path / "video_stats.ndjson.tmp").exists()


def test_failed_write_does_not_corrupt_existing_file(tmp_path):
    out = tmp_path / "video_stats.ndjson"
    write_ndjson([{"ok": 1}], out)
    original = out.read_text(encoding="utf-8")

    with pytest.raises(NDJSONWriteError):
        write_ndjson([{"bad": {1, 2, 3}}], out)

    assert out.read_text(encoding="utf-8") == original
