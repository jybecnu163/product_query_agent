"""缓存层：Redis 优先，不可用时回退内存 TTL 缓存。"""
import asyncio
import hashlib
import time
from typing import Any

from ..core.config import settings
from ..core.logging import logger


class CacheBackend:
    """缓存后端抽象接口。"""

    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl: int) -> None: ...

    async def close(self) -> None: ...


class RedisCache(CacheBackend):
    """Redis 异步缓存实现。"""

    def __init__(self, url: str) -> None:
        import redis.asyncio as aioredis

        self._client = aioredis.from_url(
            url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )

    async def get(self, key: str) -> str | None:
        return await self._client.get(key)

    async def set(self, key: str, value: str, ttl: int) -> None:
        await self._client.set(key, value, ex=ttl)

    async def close(self) -> None:
        await self._client.aclose()


class MemoryCache(CacheBackend):
    """内存 TTL 缓存，带异步锁保证并发安全。"""

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, float]] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> str | None:
        async with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            value, expiry = entry
            if time.time() > expiry:
                del self._store[key]
                return None
            return value

    async def set(self, key: str, value: str, ttl: int) -> None:
        async with self._lock:
            self._store[key] = (value, time.time() + ttl)

    async def close(self) -> None:
        async with self._lock:
            self._store.clear()


_cache_lock = asyncio.Lock()
_cache: CacheBackend | None = None


async def get_cache() -> CacheBackend:
    """获取全局缓存实例（懒加载 + 双重检查）。"""
    global _cache
    if _cache is not None:
        return _cache

    async with _cache_lock:
        if _cache is not None:
            return _cache

        _cache = MemoryCache()
        try:
            redis_cache = RedisCache(settings.redis_url)
            await redis_cache.set("__health__", "ok", 5)
            if await redis_cache.get("__health__") == "ok":
                _cache = redis_cache
                logger.info("Redis 缓存已连接：%s", settings.redis_url)
            else:
                await redis_cache.close()
        except Exception as exc:  # noqa: BLE001 - Redis 探测失败回退内存
            logger.warning("Redis 连接失败（%s），使用内存缓存", exc)

        return _cache


async def close_cache() -> None:
    """关闭缓存连接，供应用 lifespan 调用。"""
    global _cache
    if _cache is not None:
        await _cache.close()
        _cache = None


def make_cache_key(*parts: Any) -> str:
    """基于参数生成稳定的缓存键。"""
    raw = "|".join(str(p) for p in parts)
    return "product_query:" + hashlib.md5(raw.encode("utf-8")).hexdigest()
