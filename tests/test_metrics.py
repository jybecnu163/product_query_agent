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
