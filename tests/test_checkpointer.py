import pytest
from langgraph.checkpoint.memory import MemorySaver

from product_query_agent.core.config import settings
from product_query_agent.infra import checkpointer as cp


class FakeRedisSaver:
    def __init__(self, redis_url: str):
        self.redis_url = redis_url
        self.setup_called = False
        self.closed = False

    async def asetup(self):
        self.setup_called = True

    async def aclose(self):
        self.closed = True


@pytest.fixture(autouse=True)
def reset_checkpointer(monkeypatch):
    monkeypatch.setattr(cp, "_checkpointer", None)
    monkeypatch.setattr(settings, "checkpointer_backend", "memory")
    yield
    monkeypatch.setattr(cp, "_checkpointer", None)


def test_default_backend_is_memory():
    assert isinstance(cp.build_checkpointer(), MemorySaver)


def test_unknown_backend_falls_back_to_memory(monkeypatch):
    monkeypatch.setattr(settings, "checkpointer_backend", "unknown")
    assert isinstance(cp.build_checkpointer(), MemorySaver)


async def test_redis_backend_setup_and_close(monkeypatch):
    monkeypatch.setattr(settings, "checkpointer_backend", "redis")
    monkeypatch.setattr(settings, "redis_url", "redis://fake:6379/0")
    monkeypatch.setattr(cp, "AsyncRedisSaver", FakeRedisSaver)

    saver = cp.build_checkpointer()
    assert isinstance(saver, FakeRedisSaver)
    assert saver.redis_url == "redis://fake:6379/0"

    await cp.setup_checkpointer()
    assert saver.setup_called

    await cp.close_checkpointer()
    assert saver.closed
