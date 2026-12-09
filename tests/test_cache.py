from product_query_agent.infra.cache import MemoryCache, make_cache_key


async def test_memory_cache_set_get_and_expiry():
    cache = MemoryCache()
    await cache.set("k", "v", 60)
    assert await cache.get("k") == "v"

    await cache.set("k", "v", -1)
    assert await cache.get("k") is None


async def test_memory_cache_isolated_instances():
    first, second = MemoryCache(), MemoryCache()
    await first.set("k", "v", 60)
    assert await second.get("k") is None


def test_cache_key_is_stable_and_scoped():
    assert make_cache_key("a", 1) == make_cache_key("a", 1)
    assert make_cache_key("a", 1) != make_cache_key("a", 2)


def test_cache_key_is_short():
    assert len(make_cache_key("x" * 500)) < 100
