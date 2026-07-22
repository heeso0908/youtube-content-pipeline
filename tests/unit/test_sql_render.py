import pytest

from src.storage import sql_render
from src.storage.sql_render import SQL_DIR, SQL_FILES, render_sql, render_sql_file
from src.config import get_sql_variables


def test_sql_files_exist_in_order():
    assert len(SQL_FILES) == 8
    for name in SQL_FILES:
        assert (SQL_DIR / name).exists(), f"missing {name}"


def test_render_substitutes_placeholders():
    out = render_sql("db=${SNOWFLAKE_DATABASE}", {"SNOWFLAKE_DATABASE": "YT"})
    assert out == "db=YT"


def test_render_missing_variable_raises():
    with pytest.raises(KeyError):
        render_sql("db=${MISSING_VAR}", {"SNOWFLAKE_DATABASE": "YT"})


def test_all_sql_files_render_without_unresolved_placeholders():
    variables = get_sql_variables()
    for name in SQL_FILES:
        rendered = render_sql_file(SQL_DIR / name, variables)  # strict: 누락 시 KeyError
        assert "${" not in rendered, f"unresolved placeholder in {name}"


def test_rendered_sql_reflects_env_defaults():
    variables = get_sql_variables()
    rendered = render_sql_file(SQL_DIR / "07_create_raw_tables.sql", variables)
    assert "YOUTUBE_VIDEO_STATS" in rendered
    assert variables["SNOWFLAKE_DATABASE"] in rendered
