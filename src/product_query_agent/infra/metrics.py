"""指标系统：Prometheus 优先，回退内存统计。

Prometheus HTTP 服务在应用 lifespan 中显式启动，避免模块导入副作用。
"""
from ..core.config import settings
from ..core.logging import logger


class MemoryMetrics:
    """Prometheus 不可用时的内存统计（单机开发用）。"""

    def __init__(self) -> None:
        self.query_count = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.total_time = 0.0
        self.rate_limited = 0
        self.denied = 0

    def snapshot(self) -> dict:
        """返回当前指标快照。"""
        total = self.cache_hits + self.cache_misses
        return {
            "query_count": self.query_count,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "cache_hit_rate": f"{(self.cache_hits / total * 100):.1f}%" if total else "N/A",
            "avg_ms": f"{(self.total_time / self.query_count * 1000):.2f}" if self.query_count else "N/A",
            "rate_limited": self.rate_limited,
            "denied": self.denied,
        }


class Metrics:
    """统一指标门面，隔离 Prometheus 是否可用。"""

    def __init__(self) -> None:
        self.prom_available = False
        self.memory = MemoryMetrics()
        self.query_counter = None
        self.cache_counter = None
        self.query_latency = None
        self.active_requests = None
        self.rate_limit_counter = None
        self.permission_denied = None

    def setup(self) -> None:
        """在应用启动时初始化 Prometheus 导出器。"""
        if not settings.enable_prometheus or self.prom_available:
            return
        try:
            from prometheus_client import Counter, Gauge, Histogram, start_http_server

            start_http_server(settings.prometheus_port)
            self.query_counter = Counter("product_query_total", "总查询次数", ["status"])
            self.cache_counter = Counter("product_cache_total", "缓存命中/未命中", ["result"])
            self.query_latency = Histogram("product_query_latency_seconds", "查询延迟")
            self.active_requests = Gauge("product_active_requests", "当前活跃请求数")
            self.rate_limit_counter = Counter("product_rate_limit_total", "限流拒绝次数")
            self.permission_denied = Counter("product_permission_denied_total", "权限拒绝次数")
            self.prom_available = True
            logger.info("Prometheus 指标服务已启动，端口 %s", settings.prometheus_port)
        except ImportError:
            logger.warning("prometheus_client 未安装，使用内存统计")
        except Exception as exc:  # noqa: BLE001 - 指标导出失败回退内存统计
            logger.warning("Prometheus 初始化失败（%s），使用内存统计", exc)

    def record_query(self, status: str, duration: float = 0.0) -> None:
        if self.prom_available:
            self.query_counter.labels(status=status).inc()
            if duration:
                self.query_latency.observe(duration)
        else:
            self.memory.query_count += 1
            self.memory.total_time += duration

    def record_cache(self, result: str) -> None:
        if self.prom_available:
            self.cache_counter.labels(result=result).inc()
        elif result == "hit":
            self.memory.cache_hits += 1
        else:
            self.memory.cache_misses += 1

    def record_permission_denied(self) -> None:
        if self.prom_available:
            self.permission_denied.inc()
        else:
            self.memory.denied += 1

    def record_rate_limited(self) -> None:
        if self.prom_available:
            self.rate_limit_counter.inc()
        else:
            self.memory.rate_limited += 1

    def change_active_requests(self, delta: int) -> None:
        if self.prom_available:
            self.active_requests.inc() if delta > 0 else self.active_requests.dec()

    @staticmethod
    def _counter_value(counter, **labels) -> float:
        """读取 Prometheus Counter 当前值；未初始化时返回 0。"""
        if counter is None:
            return 0
        child = counter.labels(**labels) if labels else counter
        return child._value.get()

    def snapshot(self) -> dict:
        """返回与内存模式同口径的指标快照。"""
        if not self.prom_available:
            return {**self.memory.snapshot(), "source": "memory"}

        query_count = sum(
            self._counter_value(self.query_counter, status=status)
            for status in ("ok", "error", "write_rejected", "rate_limited")
        )
        cache_hits = self._counter_value(self.cache_counter, result="hit")
        cache_misses = self._counter_value(self.cache_counter, result="miss")
        total_cache = cache_hits + cache_misses

        latency_count = self.query_latency._count.get() if self.query_latency else 0
        latency_sum = self.query_latency._sum.get() if self.query_latency else 0.0

        return {
            "query_count": int(query_count),
            "cache_hits": int(cache_hits),
            "cache_misses": int(cache_misses),
            "cache_hit_rate": f"{(cache_hits / total_cache * 100):.1f}%" if total_cache else "N/A",
            "avg_ms": f"{(latency_sum / latency_count * 1000):.2f}" if latency_count else "N/A",
            "rate_limited": int(self._counter_value(self.rate_limit_counter)),
            "denied": int(self._counter_value(self.permission_denied)),
            "source": "prometheus",
        }


metrics = Metrics()

# 兼容旧接口的别名
mem_metrics = metrics.memory
