"""LangGraph Checkpointer 工厂。

默认使用内存实现；配置 ``checkpointer_backend=redis`` 时使用共享 Redis 后端，
使同一 ``thread_id`` 的会话可在多个应用实例间延续。
"""
from langgraph.checkpoint.memory import MemorySaver

from ..core.config import settings
from ..core.logging import logger

try:
    from langgraph.checkpoint.redis import AsyncRedisSaver
except ImportError:  # pragma: no cover - 依赖为可选
    AsyncRedisSaver = None

_checkpointer = None


def build_checkpointer():
    """根据配置构建全局 Checkpointer（同步创建，异步初始化）。"""
    global _checkpointer
    if _checkpointer is not None:
        return _checkpointer

    if settings.checkpointer_backend.lower() == "redis":
        if AsyncRedisSaver is None:
            logger.warning("Redis Checkpointer 依赖不可用，回退内存实现")
            _checkpointer = MemorySaver()
        else:
            _checkpointer = AsyncRedisSaver(redis_url=settings.redis_url)
            logger.info("会话状态使用 Redis Checkpointer")
    else:
        if settings.checkpointer_backend.lower() != "memory":
            logger.warning(
                "未知 Checkpointer 后端 %s，回退内存实现", settings.checkpointer_backend
            )
        _checkpointer = MemorySaver()

    return _checkpointer


async def setup_checkpointer() -> None:
    """在应用启动时初始化 Checkpointer 索引等资源。"""
    checkpointer = build_checkpointer()
    setup = getattr(checkpointer, "asetup", None)
    if setup is not None:
        await setup()


async def close_checkpointer() -> None:
    """在应用关闭时释放 Checkpointer 连接。"""
    global _checkpointer
    if _checkpointer is None:
        return
    client = getattr(_checkpointer, "_redis", None)
    close = getattr(client, "aclose", None) or getattr(_checkpointer, "aclose", None)
    if close is not None:
        await close()
    _checkpointer = None
