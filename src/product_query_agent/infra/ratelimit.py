"""按用户维度的令牌桶限流。

默认使用进程内令牌桶；设置 ``RATELIMIT_BACKEND=redis`` 时使用 Redis + Lua
原子脚本，保证多实例共享同一限流计数。Redis 不可用时回退内存。
"""
import asyncio
import time
from collections import defaultdict

from ..core.config import settings
from ..core.logging import logger

TOKEN_BUCKET_LUA = """
local key = KEYS[1]
local rate = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local data = redis.call('HMGET', key, 'tokens', 'last')
local tokens = tonumber(data[1])
local last = tonumber(data[2])
if tokens == nil or last == nil then
  tokens = capacity
  last = now
end
tokens = math.min(capacity, tokens + (now - last) * rate)
local allowed = 0
if tokens >= 1 then
  tokens = tokens - 1
  allowed = 1
end
redis.call('HSET', key, 'tokens', tokens, 'last', now)
redis.call('EXPIRE', key, math.ceil(capacity / rate) + 60)
return allowed
"""


class TokenBucket:
    """进程内令牌桶。"""

    def __init__(self, rate: float, capacity: int) -> None:
        self.rate = rate
        self.capacity = capacity
        self.tokens = float(capacity)
        self.last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, timeout: float = 0.0) -> bool:
        """尝试获取一个令牌，返回是否成功。"""
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self.last_refill
            self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
            self.last_refill = now

            if self.tokens >= 1:
                self.tokens -= 1
                return True
            if timeout <= 0:
                return False

            wait_time = (1 - self.tokens) / self.rate
            if wait_time > timeout:
                return False

        await asyncio.sleep(wait_time)
        async with self._lock:
            if self.tokens >= 1:
                self.tokens -= 1
                return True
            return False


class RedisTokenBucket:
    """基于 Redis Lua 脚本的共享令牌桶。"""

    def __init__(self, client, key: str, rate: float, capacity: int) -> None:
        self._client = client
        self.key = key
        self.rate = rate
        self.capacity = capacity

    async def acquire(self, timeout: float = 0.0) -> bool:
        # 当前调用方均使用 timeout=0；等待场景回退为立即拒绝。
        result = await self._client.eval(
            TOKEN_BUCKET_LUA,
            1,
            self.key,
            self.rate,
            self.capacity,
            time.time(),
        )
        return bool(result)


class RedisRateLimiter:
    """Redis 限流后端容器。"""

    def __init__(self, url: str) -> None:
        import redis.asyncio as aioredis

        self._client = aioredis.from_url(
            url, encoding="utf-8", decode_responses=True,
            socket_connect_timeout=1, socket_timeout=1,
        )

    def bucket(self, user_id: str) -> RedisTokenBucket:
        return RedisTokenBucket(
            self._client,
            f"ratelimit:{user_id}",
            settings.rate_limit_rps,
            settings.rate_limit_burst,
        )

    async def close(self) -> None:
        await self._client.aclose()


buckets: dict[str, TokenBucket] = defaultdict(
    lambda: TokenBucket(settings.rate_limit_rps, settings.rate_limit_burst)
)
_redis_limiter: RedisRateLimiter | None = None
_redis_failed = False


def _get_redis_limiter() -> RedisRateLimiter:
    global _redis_limiter
    if _redis_limiter is None:
        _redis_limiter = RedisRateLimiter(settings.redis_url)
    return _redis_limiter


def get_bucket(user_id: str) -> TokenBucket | RedisTokenBucket:
    """返回指定用户的令牌桶；Redis 不可用时回退内存。"""
    global _redis_failed
    if settings.ratelimit_backend.lower() == "redis" and not _redis_failed:
        try:
            return _get_redis_limiter().bucket(user_id)
        except Exception as exc:  # noqa: BLE001 - Redis 限流失败回退内存桶
            _redis_failed = True
            logger.warning("Redis 限流不可用（%s），回退内存令牌桶", exc)
    return buckets[user_id]


async def close_ratelimit() -> None:
    """应用关闭时释放 Redis 限流客户端。"""
    global _redis_limiter, _redis_failed
    if _redis_limiter is not None:
        await _redis_limiter.close()
    _redis_limiter = None
    _redis_failed = False
