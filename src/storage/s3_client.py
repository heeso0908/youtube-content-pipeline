"""AWS S3 업로드 (Raw Landing Zone).

- boto3 기본 credential chain 사용 (Access Key 를 함수 인자로 받지 않음)
- 객체 키는 '/' 만 사용, 백슬래시 금지
- 동일 객체 키가 이미 존재하면 덮어쓰지 않고 충돌 예외 발생(원본 보호)
- 오류 메시지에 Credential/Secret 을 포함하지 않음
"""
from __future__ import annotations

import logging
from pathlib import Path

from src.common.run_id import sanitize_run_id
from src.config import normalize_prefix

logger = logging.getLogger(__name__)


class S3ObjectExistsError(Exception):
    """대상 객체 키가 이미 존재 (원본 보호를 위한 충돌)."""


class S3UploadError(Exception):
    """업로드/조회 실패."""


def build_s3_object_key(
    prefix: str,
    collected_date: str,
    pipeline_run_id: str,
    filename: str,
) -> str:
    """S3 객체 키 생성.

    <prefix>/collected_date=YYYY-MM-DD/run_id=<sanitized>/<filename>
    """
    safe_run_id = sanitize_run_id(pipeline_run_id)
    clean_prefix = normalize_prefix(prefix)
    parts = [
        clean_prefix,
        f"collected_date={collected_date}",
        f"run_id={safe_run_id}",
        filename,
    ]
    key = "/".join(p for p in parts if p)
    return key


def upload_file(
    local_path: str | Path,
    bucket: str,
    object_key: str,
    client=None,
) -> str:
    """로컬 파일을 S3 에 업로드하고 s3:// URI 를 반환.

    동일 object_key 가 이미 있으면 S3ObjectExistsError 를 발생시킨다.
    """
    local_path = Path(local_path)

    if not bucket or not bucket.strip():
        raise ValueError("bucket must not be empty")
    if not object_key or not object_key.strip():
        raise ValueError("object_key must not be empty")
    if "\\" in object_key:
        raise ValueError("object_key must not contain backslashes")
    if not local_path.exists():
        raise ValueError(f"local file does not exist: {local_path}")
    if not local_path.is_file():
        raise ValueError(f"local path is not a file: {local_path}")
    if local_path.stat().st_size == 0:
        raise ValueError(f"refusing to upload empty file: {local_path}")

    if client is None:
        import boto3  # 지연 import (local_sample 등에서 boto3 없이도 키 생성 가능)

        client = boto3.client("s3")

    if _object_exists(client, bucket, object_key):
        raise S3ObjectExistsError(
            f"S3 object already exists; refusing to overwrite. "
            f"bucket={bucket} key={object_key}"
        )

    try:
        client.upload_file(str(local_path), bucket, object_key)
    except Exception as exc:  # boto3/botocore 오류를 명확한 예외로 변환
        raise S3UploadError(
            f"failed to upload to s3://{bucket}/{object_key}"
        ) from exc

    uri = f"s3://{bucket}/{object_key}"
    logger.info("uploaded %s -> %s", local_path, uri)
    return uri


def _object_exists(client, bucket: str, object_key: str) -> bool:
    """head_object 로 객체 존재 여부 확인."""
    from botocore.exceptions import ClientError

    try:
        client.head_object(Bucket=bucket, Key=object_key)
        return True
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code in ("404", "NoSuchKey", "NotFound"):
            return False
        raise S3UploadError(
            f"failed to check existence of s3://{bucket}/{object_key}"
        ) from exc
