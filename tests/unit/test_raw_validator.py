import copy

from src.validation.raw_validator import validate_raw_records


def make_record(vid="v1", date="2026-07-22"):
    return {
        "payload": {
            "id": vid,
            "snippet": {
                "channelId": "UC_x",
                "channelTitle": "채널",
                "title": "제목",
                "description": "설명",
                "publishedAt": "2026-07-10T09:00:00Z",
                "categoryId": "27",
                "tags": ["a"],
                "liveBroadcastContent": "none",
            },
            "contentDetails": {"duration": "PT5M0S"},
            "statistics": {"viewCount": "100", "likeCount": "10", "commentCount": "5"},
        },
        "_metadata": {
            "collected_at": "2026-07-22T04:00:00Z",
            "collected_date": date,
            "pipeline_run_id": "scheduled__2026-07-22T00:00:00+00:00",
            "schema_version": "1.0",
        },
    }


def test_valid_records_pass():
    result = validate_raw_records([make_record("a"), make_record("b")])
    assert result["is_valid"] is True
    assert result["record_count"] == 2
    assert result["duplicate_count"] == 0
    assert result["errors"] == []


def test_empty_list_fails():
    result = validate_raw_records([])
    assert result["is_valid"] is False
    assert result["record_count"] == 0


def test_missing_payload_fails():
    rec = make_record()
    del rec["payload"]
    assert validate_raw_records([rec])["is_valid"] is False


def test_missing_payload_id_fails():
    rec = make_record()
    del rec["payload"]["id"]
    assert validate_raw_records([rec])["is_valid"] is False


def test_missing_metadata_fails():
    rec = make_record()
    del rec["_metadata"]
    assert validate_raw_records([rec])["is_valid"] is False


def test_missing_pipeline_run_id_fails():
    rec = make_record()
    del rec["_metadata"]["pipeline_run_id"]
    assert validate_raw_records([rec])["is_valid"] is False


def test_missing_collected_at_fails():
    rec = make_record()
    del rec["_metadata"]["collected_at"]
    assert validate_raw_records([rec])["is_valid"] is False


def test_missing_collected_date_fails():
    rec = make_record()
    del rec["_metadata"]["collected_date"]
    assert validate_raw_records([rec])["is_valid"] is False


def test_duplicate_same_video_same_date_detected():
    result = validate_raw_records([make_record("dup"), make_record("dup")])
    assert result["is_valid"] is False
    assert result["duplicate_count"] == 1


def test_same_video_different_date_not_duplicate():
    result = validate_raw_records(
        [make_record("v", "2026-07-22"), make_record("v", "2026-07-23")]
    )
    assert result["duplicate_count"] == 0
    assert result["is_valid"] is True


def test_missing_optional_stats_is_warning_not_error():
    rec = make_record()
    del rec["payload"]["statistics"]["likeCount"]
    del rec["payload"]["statistics"]["commentCount"]
    del rec["payload"]["snippet"]["tags"]
    result = validate_raw_records([rec])
    assert result["is_valid"] is True
    assert len(result["warnings"]) >= 1


def test_non_serializable_detected():
    rec = make_record()
    rec["payload"]["statistics"]["weird"] = {1, 2, 3}  # set 은 JSON 직렬화 불가
    assert validate_raw_records([rec])["is_valid"] is False


def test_bad_date_format_detected():
    rec = make_record()
    rec["_metadata"]["collected_date"] = "2026/07/22"
    assert validate_raw_records([rec])["is_valid"] is False


def test_non_tz_collected_at_detected():
    rec = make_record()
    rec["_metadata"]["collected_at"] = "2026-07-22T04:00:00"  # offset 없음
    assert validate_raw_records([rec])["is_valid"] is False


def test_record_count_exceeds_expected_max_detected():
    recs = [make_record("a"), make_record("b"), make_record("c")]
    result = validate_raw_records(copy.deepcopy(recs), expected_max=2)
    assert result["is_valid"] is False
