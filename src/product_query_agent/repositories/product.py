"""产品数据访问：所有产品相关 SQL 集中于此。"""
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..core.logging import logger
from ..infra.database import get_engine

PRODUCT_COLUMNS = ("id", "name", "stock", "price", "start_time", "end_time", "version")


def _serialize(row, columns) -> dict[str, Any]:
    """把数据库行转成可 JSON 序列化的字典。"""
    data = dict(zip(columns, row))
    for key, value in data.items():
        if hasattr(value, "isoformat"):
            data[key] = value.isoformat()
        elif hasattr(value, "__float__") and not isinstance(value, (int, float)):
            data[key] = float(value)
    return data


async def fetch_active_products(name: str = "", limit: int = 20) -> list[dict]:
    """按名称模糊查询当前有效的产品。空名称表示查询全部。"""
    sql = text("""
        SELECT id, name, stock, price, start_time, end_time, version
        FROM product
        WHERE name LIKE :name_pattern
          AND :now BETWEEN start_time AND end_time
        ORDER BY id DESC
        LIMIT :limit
    """)
    async with get_engine().connect() as conn:
        result = await conn.execute(sql, {
            "name_pattern": f"%{name}%",
            "now": datetime.now(),
            "limit": limit,
        })
        return [_serialize(row, PRODUCT_COLUMNS) for row in result.fetchall()]


async def execute_readonly_sql(sql_text: str) -> list[dict]:
    """执行已通过安全校验的只读 SQL，返回字典列表。"""
    async with get_engine().connect() as conn:
        result = await conn.execute(text(sql_text))
        columns = list(result.keys())
        return [_serialize(row, columns) for row in result.fetchall()]


async def fetch_low_stock_products(threshold: int) -> list[tuple]:
    """查询库存低于阈值的有效产品，返回 (id, name, stock)。"""
    async with get_engine().connect() as conn:
        result = await conn.execute(
            text("""
                SELECT id, name, stock FROM product
                WHERE stock < :threshold
                  AND NOW() BETWEEN start_time AND end_time
            """),
            {"threshold": threshold},
        )
        return result.fetchall()


async def safe_fetch_active_products(name: str = "") -> tuple[list[dict], str | None]:
    """查询产品；数据库异常时返回空结果与错误信息，不中断主流程。"""
    try:
        return await fetch_active_products(name), None
    except SQLAlchemyError as exc:
        logger.exception("数据库查询失败：%s", exc)
        return [], "数据库查询出错，请稍后重试"
