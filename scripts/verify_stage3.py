"""Stage 3 오프라인 검증 (외부 AWS/Snowflake 연결 없음).

- 8개 SQL 파일 strict 렌더링
- 미해결 ${...} placeholder 검사
- Snowflake Loader 모듈 import 확인

verify_stage3.ps1 이 Docker(Python 3.11) 안에서 이 스크립트를 실행한다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import get_sql_variables  # noqa: E402
from src.storage.sql_render import SQL_DIR, SQL_FILES, render_sql_file  # noqa: E402


def main() -> int:
    ok = True
    variables = get_sql_variables()

    for name in SQL_FILES:
        try:
            rendered = render_sql_file(SQL_DIR / name, variables)  # strict: 누락 시 예외
        except Exception as exc:  # noqa: BLE001
            print(f"[FAIL] render {name}: {exc}")
            ok = False
            continue
        if "${" in rendered:
            print(f"[FAIL] unresolved placeholder in {name}")
            ok = False
        else:
            print(f"[OK]   render {name}")

    try:
        import src.storage.snowflake_loader  # noqa: F401
        print("[OK]   import snowflake_loader (no external connection)")
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] import snowflake_loader: {exc}")
        ok = False

    print("VERIFY_STAGE3:", "SUCCESS" if ok else "FAILURE")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
