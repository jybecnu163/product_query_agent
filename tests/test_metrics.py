from product_query_agent.infra.metrics import Metrics


def test_memory_metrics_counters():
    metrics = Metrics()
    metrics.record_query("ok", 0.1)
    metrics.record_cache("hit")
    metrics.record_cache("miss")
    metrics.record_rate_limited()
    metrics.record_permission_denied()

    snapshot = metrics.snapshot()
    assert snapshot["query_count"] == 1
    assert snapshot["cache_hits"] == 1
    assert snapshot["cache_misses"] == 1
    assert snapshot["rate_limited"] == 1
    assert snapshot["denied"] == 1
    assert snapshot["avg_ms"] == "100.00"
    assert snapshot["source"] == "memory"


class FakeValue:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


class FakeChild:
    def __init__(self, value):
        self._value = FakeValue(value)


class FakeCounter:
    def __init__(self, values):
        self.values = values
        self._value = FakeValue(sum(values.values()))

    def labels(self, **labels):
        key = next(iter(labels.values()))
        return FakeChild(self.values.get(key, 0))


class FakeHistogram:
    def __init__(self, count, total):
        self._count = FakeValue(count)
        self._sum = FakeValue(total)


def test_prometheus_snapshot_uses_same_schema():
    metrics = Metrics()
    metrics.prom_available = True
    metrics.query_counter = FakeCounter({"ok": 2, "error": 1})
    metrics.cache_counter = FakeCounter({"hit": 3, "miss": 1})
    metrics.query_latency = FakeHistogram(count=3, total=0.3)
    metrics.rate_limit_counter = FakeCounter({"": 2})
    metrics.permission_denied = FakeCounter({"": 1})

    snapshot = metrics.snapshot()
    assert snapshot["source"] == "prometheus"
    assert snapshot["query_count"] == 3
    assert snapshot["cache_hits"] == 3
    assert snapshot["cache_misses"] == 1
    assert snapshot["cache_hit_rate"] == "75.0%"
    assert snapshot["avg_ms"] == "100.00"
    assert snapshot["rate_limited"] == 2
    assert snapshot["denied"] == 1
