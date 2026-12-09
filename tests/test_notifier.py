import asyncio
from unittest.mock import AsyncMock

import pytest

from product_query_agent.core.config import settings
from product_query_agent.infra.notifier import _build_payload, send_alert
from product_query_agent.services import tasks as tasks_module


class FakeCache:
    def __init__(self, store=None):
        self.store = store or {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value


def test_build_payload_by_channel(monkeypatch):
    monkeypatch.setattr(settings, "alert_webhook_type", "wecom")
    assert _build_payload("hi")["text"]["content"] == "hi"

    monkeypatch.setattr(settings, "alert_webhook_type", "dingtalk")
    assert "content" in _build_payload("hi")["text"]

    monkeypatch.setattr(settings, "alert_webhook_type", "feishu")
    assert _build_payload("hi")["content"]["text"] == "hi"


async def test_send_alert_without_webhook(monkeypatch):
    monkeypatch.setattr(settings, "alert_webhook_url", "")
    assert await send_alert("hi") is False


async def test_stock_monitor_deduplicates(monkeypatch):
    cache = FakeCache()
    monkeypatch.setattr(
        tasks_module, "fetch_low_stock_products",
        AsyncMock(return_value=[(1, "iPhone 13", 2)]),
    )
    monkeypatch.setattr(tasks_module, "get_cache", AsyncMock(return_value=cache))

    async def fake_send(message):
        fake_send.calls.append(message)
        return True

    fake_send.calls = []
    monkeypatch.setattr(tasks_module, "send_alert", fake_send)

    async def stop_after_one_cycle(seconds):
        raise asyncio.CancelledError()

    monkeypatch.setattr(tasks_module.asyncio, "sleep", stop_after_one_cycle)

    with pytest.raises(asyncio.CancelledError):
        await tasks_module.stock_monitor_task()
    assert len(fake_send.calls) == 1

    with pytest.raises(asyncio.CancelledError):
        await tasks_module.stock_monitor_task()
    assert len(fake_send.calls) == 1
