"""Prompt 版本数据访问，带 TTL 缓存。"""
import time

from sqlalchemy import text

from ..core.config import settings
from ..core.constants import FALLBACK_SYSTEM_PROMPT
from ..core.logging import logger
from ..infra.database import get_engine

# version -> (content, expires_at)
_prompt_cache: dict[str, tuple[str, float]] = {}


def clear_prompt_cache(version: str | None = None) -> None:
    """清空 Prompt 缓存；指定 version 时只清该版本。"""
    if version is None:
        _prompt_cache.clear()
    else:
        _prompt_cache.pop(version, None)


async def get_prompt(version: str | None = None) -> str:
    """按版本号获取 prompt（内存 TTL → 数据库 → 兜底）。"""
    version = version or settings.default_prompt_version
    now = time.monotonic()
    cached = _prompt_cache.get(version)
    if cached is not None and cached[1] > now:
        return cached[0]

    content = None
    try:
        async with get_engine().connect() as conn:
            result = await conn.execute(
                text("SELECT content FROM prompt_version WHERE version = :v AND is_active = 1"),
                {"v": version},
            )
            row = result.fetchone()
            content = row[0] if row else None
    except Exception as exc:  # noqa: BLE001 - Prompt 读取失败使用兜底内容
        logger.warning("读取 prompt 版本失败：%s", exc)

    if not content:
        content = FALLBACK_SYSTEM_PROMPT
        logger.warning("Prompt 版本 %s 不存在，使用兜底", version)

    _prompt_cache[version] = (content, now + settings.prompt_cache_ttl)
    return content


async def list_prompts() -> list[dict]:
    """列出全部 prompt 版本。"""
    async with get_engine().connect() as conn:
        result = await conn.execute(text("""
            SELECT version, description, is_active, created_at
            FROM prompt_version
            ORDER BY created_at DESC
        """))
        return [dict(r._mapping) for r in result.fetchall()]
