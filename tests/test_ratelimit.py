import pytest

from product_query_agent.core.config import settings
from product_query_agent.infra import ratelimit as rl
from product_query_agent.infra.ratelimit import TokenBucket, get_bucket


class FakeBucket:
    def __init__(self, result: bool = True):
        self.result = result
        self.calls = 0

    async def acquire(self, timeout: float = 0.0) -> bool:
        self.calls += 1
        return self.result


class FakeLimiter:
    def __init__(self, bucket: FakeBucket | None = None, fail: bool = False):
        self.bucket_instance = bucket or FakeBucket()
        self.fail = fail
        self.closed = False

    def bucket(self, user_id: str) -> FakeBucket:
        if self.fail:
            raise RuntimeError("redis down")
        return self.bucket_instance

    async def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def reset_backend(monkeypatch):
    monkeypatch.setattr(settings, "ratelimit_backend", "memory")
    monkeypatch.setattr(rl, "_redis_limiter", None)
    monkeypatch.setattr(rl, "_redis_failed", False)
    yield
    monkeypatch.setattr(rl, "_redis_limiter", None)
    monkeypatch.setattr(rl, "_redis_failed", False)


async def test_token_bucket_consumes_tokens():
    bucket = TokenBucket(rate=0.001, capacity=1)
    assert await bucket.acquire() is True
    assert await bucket.acquire() is False


async def test_token_bucket_refills(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("product_query_agent.infra.ratelimit.time.monotonic", lambda: clock[0])

    bucket = TokenBucket(rate=1, capacity=1)
    assert await bucket.acquire() is True
    assert await bucket.acquire() is False

    clock[0] += 1.1
    assert await bucket.acquire() is True


def test_buckets_are_per_user():
    assert get_bucket("user-a") is not get_bucket("user-b")


async def test_redis_backend_returns_shared_bucket(monkeypatch):
    monkeypatch.setattr(settings, "ratelimit_backend", "redis")
    fake_limiter = FakeLimiter(FakeBucket(result=True))
    monkeypatch.setattr(rl, "_redis_limiter", fake_limiter)

    bucket = get_bucket("user-a")
    assert bucket is fake_limiter.bucket_instance
    assert await bucket.acquire() is True


def test_redis_failure_falls_back_to_memory(monkeypatch):
    monkeypatch.setattr(settings, "ratelimit_backend", "redis")
    monkeypatch.setattr(rl, "_redis_limiter", FakeLimiter(fail=True))

    assert isinstance(get_bucket("user-a"), TokenBucket)
    assert rl._redis_failed is True


async def test_close_ratelimit_closes_redis_client(monkeypatch):
    monkeypatch.setattr(settings, "ratelimit_backend", "redis")
    fake_limiter = FakeLimiter()
    monkeypatch.setattr(rl, "_redis_limiter", fake_limiter)

    await rl.close_ratelimit()
    assert fake_limiter.closed
    assert rl._redis_limiter is None
