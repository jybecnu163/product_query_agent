"""告警通知：未配置 Webhook 时只记录日志。"""
from ..core.config import settings
from ..core.logging import logger


def _build_payload(message: str) -> dict:
    """按渠道类型构造消息体。"""
    if settings.alert_webhook_type == "dingtalk":
        return {"msgtype": "text", "text": {"content": message}}
    if settings.alert_webhook_type == "feishu":
        return {"msg_type": "text", "content": {"text": message}}
    # 默认企业微信
    return {"msgtype": "text", "text": {"content": message}}


async def send_alert(message: str) -> bool:
    """发送告警；失败返回 False，绝不影响调用方主流程。"""
    if not settings.alert_webhook_url:
        logger.warning("[告警] %s", message)
        return False

    try:
        import httpx

        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.post(
                settings.alert_webhook_url, json=_build_payload(message)
            )
        response.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001 - 通知失败不应中断监控任务
        logger.warning("发送告警失败：%s", exc)
        return False
