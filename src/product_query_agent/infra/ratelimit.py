"""按用户维度的令牌桶限流。"""
import asyncio
import time
from collections import defaultdict

from ..core.config import settings


class TokenBucket:
    """令牌桶：按速率补充令牌，取不到即拒绝。"""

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


buckets: dict[str, TokenBucket] = defaultdict(
    lambda: TokenBucket(settings.rate_limit_rps, settings.rate_limit_burst)
)


def get_bucket(user_id: str) -> TokenBucket:
    """返回指定用户的令牌桶。"""
    return buckets[user_id]
