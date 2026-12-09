from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from product_query_agent.core.constants import WRITE_REJECT_MESSAGE
from product_query_agent.core.security import UserContext
from product_query_agent.services import agent as agent_module


class FakeBucket:
    def __init__(self, allowed: bool = True):
        self.allowed = allowed

    async def acquire(self, timeout: float = 0.0) -> bool:
        return self.allowed


async def _event_stream(events):
    for event in events:
        yield event


@pytest.fixture
def user():
    return UserContext(user_id="u1", role="user", allowed_prefixes=["MacBook"])


@pytest.fixture(autouse=True)
def patch_dependencies(monkeypatch):
    monkeypatch.setattr(agent_module, "get_prompt", AsyncMock(return_value="system prompt"))
    monkeypatch.setattr(agent_module, "log_query", AsyncMock())
    monkeypatch.setattr(agent_module, "get_bucket", lambda user_id: FakeBucket())
    monkeypatch.setattr(agent_module.metrics, "record_rate_limited", lambda: None)
    monkeypatch.setattr(agent_module.metrics, "change_active_requests", lambda delta: None)


async def test_ask_async_rejects_write_intent(user, monkeypatch):
    result = await agent_module.ask_async("把库存改成 10", user)
    assert result == WRITE_REJECT_MESSAGE
    agent_module.log_query.assert_awaited_once()
    assert agent_module.log_query.await_args.args[5] == "write_rejected"


async def test_ask_async_rate_limited(user, monkeypatch):
    monkeypatch.setattr(agent_module, "get_bucket", lambda user_id: FakeBucket(False))
    result = await agent_module.ask_async("库存是多少", user)
    assert "频繁" in result
    assert agent_module.log_query.await_args.args[5] == "rate_limited"


async def test_ask_async_success(user, monkeypatch):
    message = SimpleNamespace(content="答案", tool_calls=[{"name": "query_active_product"}], type="ai")
    monkeypatch.setattr(
        agent_module.graph,
        "ainvoke",
        AsyncMock(return_value={"messages": [message]}),
    )
    result = await agent_module.ask_async("iPhone 库存", user, prompt_version="v1")
    assert result == "答案"
    assert agent_module.log_query.await_args.args[5] == "ok"
    assert "query_active_product" in agent_module.log_query.await_args.args[3]


async def test_ask_async_error_is_logged(user, monkeypatch):
    async def fail(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(agent_module.graph, "ainvoke", fail)
    result = await agent_module.ask_async("iPhone 库存", user)
    assert "boom" in result
    assert agent_module.log_query.await_args.args[5] == "error"


async def test_ask_stream_write_and_rate_limit(user, monkeypatch):
    chunks = [c async for c in agent_module.ask_stream("删除产品", user)]
    assert chunks == [WRITE_REJECT_MESSAGE]

    monkeypatch.setattr(agent_module, "get_bucket", lambda user_id: FakeBucket(False))
    chunks = [c async for c in agent_module.ask_stream("库存", user)]
    assert "频繁" in chunks[0]


async def test_ask_stream_emits_tokens(user, monkeypatch):
    events = [
        {"event": "on_chat_model_stream", "data": {"chunk": SimpleNamespace(content="A")}},
        {"event": "on_chat_model_stream", "data": {"chunk": SimpleNamespace(content="")}},
    ]
    monkeypatch.setattr(
        agent_module.graph, "astream_events", lambda *a, **kw: _event_stream(events)
    )
    chunks = [c async for c in agent_module.ask_stream("库存", user)]
    assert chunks == ["A"]


async def test_thinking_stream_write_and_rate_limit(user, monkeypatch):
    events = [e async for e in agent_module.ask_stream_with_thinking("更新库存", user)]
    assert [e["type"] for e in events] == ["thinking", "token", "done"]

    monkeypatch.setattr(agent_module, "get_bucket", lambda user_id: FakeBucket(False))
    events = [e async for e in agent_module.ask_stream_with_thinking("库存", user)]
    assert events[-1]["type"] == "done"


async def test_thinking_stream_events(user, monkeypatch):
    chunk = SimpleNamespace(
        content="答案", additional_kwargs={"reasoning_content": "思考中"}
    )
    events = [
        {
            "event": "on_chain_start", "name": "agent",
            "metadata": {"langgraph_node": "agent"},
        },
        {"event": "on_chat_model_start", "name": "llm", "metadata": {"langgraph_node": "agent"}},
        {
            "event": "on_chat_model_stream", "name": "llm",
            "metadata": {"langgraph_node": "agent"}, "data": {"chunk": chunk},
        },
        {
            "event": "on_tool_start", "name": "query_active_product",
            "data": {"input": {"name": "iPhone"}},
        },
        {"event": "on_tool_end", "name": "query_active_product", "data": {"output": "x" * 1600}},
        {
            "event": "on_chain_end", "name": "agent",
            "metadata": {"langgraph_node": "agent"},
        },
    ]
    monkeypatch.setattr(
        agent_module.graph, "astream_events", lambda *a, **kw: _event_stream(events)
    )
    result = [e async for e in agent_module.ask_stream_with_thinking("库存", user)]
    types = [e["type"] for e in result]
    assert "node_start" in types
    assert "thinking" in types
    assert "token" in types
    assert "tool_start" in types
    assert "tool_end" in types
    assert types[-1] == "done"
    assert "已截断" in next(e["output"] for e in result if e["type"] == "tool_end")


async def test_thinking_stream_error_event(user, monkeypatch):
    async def fail(*args, **kwargs):
        raise RuntimeError("boom")
        yield

    monkeypatch.setattr(agent_module.graph, "astream_events", fail)
    result = [e async for e in agent_module.ask_stream_with_thinking("库存", user)]
    assert result[-1]["type"] == "error"
