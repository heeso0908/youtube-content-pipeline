"""sql/ 초기화 스크립트의 ${VAR} placeholder 를 환경변수 값으로 치환.

- 미해결 placeholder 가 있으면 KeyError 를 발생시켜 누락을 조기에 발견한다(strict).
- 실제 Secret(비밀번호)은 치환 변수에 포함하지 않는다. (src.config.get_sql_variables 참고)

CLI:
    python -m src.storage.sql_render sql/04_create_storage_integration.sql
"""
from __future__ import annotations

import string
import sys
from pathlib import Path

from src.config import get_sql_variables

REPO_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = REPO_ROOT / "sql"

# 초기화 스크립트 실행 순서
SQL_FILES = [
    "01_create_roles.sql",
    "02_create_database_and_schemas.sql",
    "03_create_warehouse.sql",
    "04_create_storage_integration.sql",
    "05_create_file_format.sql",
    "06_create_external_stage.sql",
    "07_create_raw_tables.sql",
    "08_create_monitoring_tables.sql",
]


def render_sql(text: str, variables: dict, *, strict: bool = True) -> str:
    template = string.Template(text)
    if strict:
        return template.substitute(variables)  # 누락 시 KeyError
    return template.safe_substitute(variables)


def render_sql_file(path: str | Path, variables: dict | None = None, *, strict: bool = True) -> str:
    variables = variables if variables is not None else get_sql_variables()
    text = Path(path).read_text(encoding="utf-8")
    return render_sql(text, variables, strict=strict)


def main(argv: list[str]) -> int:
    # 렌더링 결과에는 UTF-8(한글·em-dash 등)이 포함될 수 있으므로 콘솔 인코딩과
    # 무관하게 출력되도록 stdout 을 UTF-8 로 재설정한다(Windows cp949 등).
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    if not argv:
        print("usage: python -m src.storage.sql_render <sql-file>", file=sys.stderr)
        return 2
    print(render_sql_file(argv[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
