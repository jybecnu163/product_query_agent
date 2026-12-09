from product_query_agent.infra.ratelimit import TokenBucket, get_bucket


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
