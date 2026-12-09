"""Prompt 版本数据访问。"""
from typing import Dict, Optional

from sqlalchemy import text

from ..core.config import settings
from ..core.constants import FALLBACK_SYSTEM_PROMPT
from ..core.logging import logger
from ..infra.database import get_engine

_prompt_cache: Dict[str, str] = {}


async def get_prompt(version: Optional[str] = None) -> str:
    """按版本号获取 prompt（内存 → 数据库 → 兜底）。"""
    version = version or settings.default_prompt_version
    if version in _prompt_cache:
        return _prompt_cache[version]

    content = None
    try:
        async with get_engine().connect() as conn:
            result = await conn.execute(
                text("SELECT content FROM prompt_version WHERE version = :v AND is_active = 1"),
                {"v": version},
            )
            row = result.fetchone()
            content = row[0] if row else None
    except Exception as exc:
        logger.warning("读取 prompt 版本失败：%s", exc)

    if not content:
        content = FALLBACK_SYSTEM_PROMPT
        logger.warning("Prompt 版本 %s 不存在，使用兜底", version)

    _prompt_cache[version] = content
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
