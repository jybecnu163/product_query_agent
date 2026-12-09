"""后台任务：低库存监控与语义索引定时重建。"""
import asyncio

from ..core.config import settings
from ..core.logging import logger
from ..infra.semantic import semantic_rebuild_task  # noqa: F401  供 app 统一导入
from ..repositories.product import fetch_low_stock_products

_notified: set[int] = set()


async def stock_monitor_task() -> None:
    """定期检查低库存产品并记录告警。"""
    while True:
        try:
            rows = await fetch_low_stock_products(settings.low_stock_threshold)
            for product_id, name, stock in rows:
                if product_id in _notified:
                    continue
                _notified.add(product_id)
                logger.warning("[库存告警] %s 库存仅剩 %s 件", name, stock)
                # TODO: 对接通知渠道（企业微信 / 钉钉 / 邮件）
        except Exception as exc:  # noqa: BLE001 - 后台任务需持续运行
            logger.exception("库存监控异常：%s", exc)

        await asyncio.sleep(settings.stock_monitor_interval)
