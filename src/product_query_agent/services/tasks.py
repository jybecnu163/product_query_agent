"""后台任务：低库存监控与语义索引定时重建。"""
import asyncio

from ..core.config import settings
from ..core.logging import logger
from ..infra.cache import get_cache
from ..infra.notifier import send_alert
from ..infra.semantic import semantic_rebuild_task  # noqa: F401  供 app 统一导入
from ..repositories.product import fetch_low_stock_products


async def stock_monitor_task() -> None:
    """定期检查低库存产品并通过 Webhook 告警（带 TTL 去重）。"""
    while True:
        try:
            rows = await fetch_low_stock_products(settings.low_stock_threshold)
            cache = await get_cache()
            for product_id, name, stock in rows:
                key = f"alert:low_stock:{product_id}"
                if await cache.get(key) is not None:
                    continue
                await cache.set(key, "1", settings.alert_dedup_ttl)
                message = f"[库存告警] {name} 库存仅剩 {stock} 件"
                logger.warning(message)
                await send_alert(message)
        except Exception as exc:  # noqa: BLE001 - 后台任务需持续运行
            logger.exception("库存监控异常：%s", exc)

        await asyncio.sleep(settings.stock_monitor_interval)
