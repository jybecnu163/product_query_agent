from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from product_query_agent.core.security import UserContext
from product_query_agent.services import sql_generator
from product_query_agent.services.sql_generator import (
    apply_permission_filter,
    build_name_filter,
    generate_sql,
    validate_readonly_sql,
)

VALID_SQL = (
    "SELECT name, stock FROM product "
    "WHERE NOW() BETWEEN start_time AND end_time"
)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("最贵2个手机", "name LIKE '%iPhone%'"),
        (" MacBook 的库存", "name LIKE '%MacBook%'"),
        ("所有产品的平均价格", None),
    ],
)
def test_build_name_filter(question, expected):
    result = build_name_filter(question)
    if expected is None:
        assert result is None
    else:
        assert expected in result


@pytest.mark.parametrize(
    "sql",
    [
        VALID_SQL,
        "select avg(price) from product where now() between start_time and end_time",
        "SELECT * FROM product WHERE start_time <= NOW() AND end_time >= NOW()",
    ],
)
def test_valid_readonly_sql(sql):
    assert validate_readonly_sql(sql) is None


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM product",
        "SELECT 1; DROP TABLE product",
        "UPDATE product SET stock = 0",
        "SHOW TABLES",
        "",
        "SELECT name FROM product",
        "SELECT name FROM product INTO OUTFILE '/tmp/x' WHERE NOW() BETWEEN start_time AND end_time",
        "SELECT SLEEP(10) FROM product WHERE NOW() BETWEEN start_time AND end_time",
    ],
)
def test_reject_unsafe_sql(sql):
    assert validate_readonly_sql(sql) is not None


def test_permission_filter_injects_prefixes():
    user = UserContext(user_id="u1", role="user", allowed_prefixes=["MacBook", "iPad"])
    sql = apply_permission_filter(VALID_SQL, user)
    assert "name LIKE 'MacBook%'" in sql
    assert "name LIKE 'iPad%'" in sql
    assert "AND (name LIKE" in sql
    assert validate_readonly_sql(sql) is None


def test_permission_filter_denies_user_without_prefixes():
    user = UserContext(user_id="u1", role="user")
    sql = apply_permission_filter(VALID_SQL, user)
    assert "1 = 0" in sql
    assert validate_readonly_sql(sql) is None


def test_admin_sql_is_not_filtered():
    user = UserContext(user_id="admin", role="admin")
    assert apply_permission_filter(VALID_SQL, user) == VALID_SQL


async def test_generate_sql_injects_server_side_permission(monkeypatch):
    llm = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(content=VALID_SQL)))
    monkeypatch.setattr(sql_generator, "raw_llm", llm)

    user = UserContext(user_id="u1", role="user", allowed_prefixes=["MacBook"])
    sql, error = await generate_sql("所有产品的库存", user)

    assert error is None
    assert "name LIKE 'MacBook%'" in sql
