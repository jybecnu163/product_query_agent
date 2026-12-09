import pytest

from product_query_agent.services.sql_generator import (
    build_name_filter,
    validate_readonly_sql,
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
        "SELECT name, stock FROM product",
        "select avg(price) from product where now() between start_time and end_time",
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
    ],
)
def test_reject_unsafe_sql(sql):
    assert validate_readonly_sql(sql) is not None
