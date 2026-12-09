"""数据库引擎与 SQL 审计钩子。

业务代码不直接导入 engine，统一通过 :func:`get_engine` 获取，
便于测试时替换或注入不同的引擎。
"""
import time

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from ..core.config import settings
from ..core.logging import sql_logger
from ..core.security import current_user

_engine: AsyncEngine | None = None


def get_engine() -> AsyncEngine:
    """获取（懒加载）全局异步数据库引擎。"""
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            settings.db_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
            pool_recycle=3600,
            echo=False,
        )

        @event.listens_for(_engine.sync_engine, "before_cursor_execute")
        def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
            context._query_start_time = time.monotonic()
            sql_logger.debug("SQL 开始 | %s | params=%s", statement.strip()[:120], parameters)

        @event.listens_for(_engine.sync_engine, "after_cursor_execute")
        def _after_cursor_execute(conn, cursor, statement, parameters, context, executemany):
            duration_ms = (time.monotonic() - getattr(context, "_query_start_time", 0)) * 1000
            user = current_user.get()
            sql_logger.info(
                "SQL 完成 | user=%s duration_ms=%.2f | %s",
                user.user_id if user else "anonymous",
                duration_ms,
                statement.strip()[:80],
            )

    return _engine


async def dispose_engine() -> None:
    """应用关闭时释放连接池。"""
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None
