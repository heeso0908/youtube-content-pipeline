"""Airflow run_id 를 파일시스템/S3 경로에 안전한 값으로 정제.

여러 모듈에서 중복 구현하지 않도록 이 한 곳에서만 관리한다.
정제값에는 원본 run_id 의 짧은 해시를 덧붙여, 서로 다른 원본이 같은 정제값으로
충돌할 가능성을 낮춘다(해시는 Secret 목적이 아니라 충돌 방지 목적).
"""
from __future__ import annotations

import hashlib
import re

_HASH_LEN = 8
_MAX_BASE_LEN = 100
# Windows 금지 문자 + 경로 구분자 + 공백
_UNSAFE = re.compile(r'[<>:"/\\|?*\s]')


def sanitize_run_id(run_id: str) -> str:
    """run_id 를 경로 안전 문자열 + 짧은 해시 접미사로 변환.

    예) 'scheduled__2026-07-23T00:00:00+00:00'
        -> 'scheduled__2026-07-23T00-00-00_00-00_a1b2c3d4'
    """
    original = run_id if run_id is not None else ""
    base = original.strip()
    # 가독성을 위한 명시적 치환 (기대 포맷과 일치)
    base = base.replace(":", "-").replace("+", "_")
    # 남은 경로 부적합 문자 치환
    base = _UNSAFE.sub("-", base)
    base = base.strip("-_")
    if not base:
        base = "run"
    if len(base) > _MAX_BASE_LEN:
        base = base[:_MAX_BASE_LEN].rstrip("-_")
    digest = hashlib.sha256(original.encode("utf-8")).hexdigest()[:_HASH_LEN]
    return f"{base}_{digest}"
