import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from product_query_agent.api import app as app_module
from product_query_agent.api.auth import create_access_token
from product_query_agent.api.routers import admin as admin_router
from product_query_agent.api.routers import chat as chat_router
from product_query_agent.api.routers import feedback as feedback_router
from product_query_agent.api.routers import products as products_router
from product_query_agent.core.security import UserContext


async def _noop_task():
    await asyncio.sleep(3600)


def auth_headers(role: str = "admin", user_id: str = "admin_001") -> dict:
    token = create_access_token(UserContext(user_id=user_id, role=role))
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def _patched_app(monkeypatch):
    monkeypatch.setattr(app_module, "semantic_index", AsyncMock())
    monkeypatch.setattr(app_module, "stock_monitor_task", _noop_task)
    monkeypatch.setattr(app_module, "semantic_rebuild_task", _noop_task)
    return app_module.create_app()


@pytest.fixture
def client(_patched_app):
    with TestClient(_patched_app) as test_client:
        yield test_client


@pytest.fixture
def error_client(_patched_app):
    with TestClient(_patched_app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_request_id_header(client):
    generated = client.get("/test")
    assert generated.headers["X-Request-Id"]

    propagated = client.get("/test", headers={"X-Request-Id": "my-request-id"})
    assert propagated.headers["X-Request-Id"] == "my-request-id"


def test_pages_and_static_assets(client):
    assert "测试台" in client.get("/test").text
    assert "管理看板" in client.get("/admin").text
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/static/js/chat.js").status_code == 200


def test_metrics_requires_admin(client):
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers=auth_headers(role="user")).status_code == 403
    assert client.get("/metrics", headers=auth_headers()).status_code == 200


def test_normal_user_cannot_rebuild_semantic_index(client):
    response = client.post(
        "/admin/semantic/rebuild", headers=auth_headers(role="user", user_id="u1")
    )
    assert response.status_code == 403


def test_chat_endpoint_ignores_spoofed_user_header(client, monkeypatch):
    monkeypatch.setattr(chat_router, "ask_async", AsyncMock(return_value="这是答案"))
    response = client.post(
        "/chat",
        json={"question": "iPhone 15 的库存？", "thread_id": "t1"},
        headers={**auth_headers(), "X-User-Id": "attacker"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "answer": "这是答案", "user_id": "admin_001", "thread_id": "t1",
    }


def test_chat_requires_token(client):
    assert client.post("/chat", json={"question": "库存？"}).status_code == 401


def test_invalid_question_is_rejected(client):
    response = client.post(
        "/chat", json={"question": ""}, headers=auth_headers()
    )
    assert response.status_code == 422


def test_invalid_feedback_rating(client):
    response = client.post("/feedback", json={
        "thread_id": "t1", "question": "q", "answer": "a", "rating": 0,
    }, headers=auth_headers())
    assert response.json()["success"] is False


async def _token_stream(chunks):
    for chunk in chunks:
        yield chunk


def test_chat_stream_endpoint(client, monkeypatch):
    async def fake_stream(question, user, thread_id):
        for chunk in ["第一行\n第二行", "结束"]:
            yield chunk

    monkeypatch.setattr(chat_router, "ask_stream", fake_stream)
    response = client.post(
        "/chat/stream", json={"question": "库存？"}, headers=auth_headers()
    )
    assert response.status_code == 200
    assert "第一行\\n第二行" in response.text
    assert "[DONE]" in response.text


def test_chat_thinking_stream_endpoint(client, monkeypatch):
    async def fake_stream(question, user, thread_id):
        yield {"type": "thinking", "content": "分析中"}
        yield {"type": "token", "content": "答案"}

    monkeypatch.setattr(chat_router, "ask_stream_with_thinking", fake_stream)
    response = client.post(
        "/chat/stream_thinking", json={"question": "库存？"}, headers=auth_headers()
    )
    assert '"type": "thinking"' in response.text
    assert '"content": "答案"' in response.text


def test_export_endpoint(client, monkeypatch):
    class FakeTool:
        async def ainvoke(self, args):
            return '{"found": true, "products": [{"id": 1, "name": "iPhone", "stock": 3, "price": 10}]}'

    monkeypatch.setattr(chat_router, "query_active_product", FakeTool())
    response = client.post(
        "/chat/export", json={"question": "iPhone"}, headers=auth_headers()
    )
    assert response.status_code == 200
    assert "iPhone" in response.text
    assert response.headers["content-type"].startswith("text/csv")


def test_products_endpoint(client, monkeypatch):
    class FakeTool:
        async def ainvoke(self, args):
            return '{"found": true, "products": []}'

    monkeypatch.setattr(products_router, "query_active_product", FakeTool())
    response = client.get("/products", headers=auth_headers())
    assert response.json()["found"] is True
    assert response.json()["products"] == []


def test_feedback_success(client, monkeypatch):
    monkeypatch.setattr(feedback_router, "record_feedback", AsyncMock(return_value=True))
    response = client.post("/feedback", json={
        "thread_id": "t1", "question": "q", "answer": "a", "rating": 1,
    }, headers=auth_headers())
    assert response.json()["success"] is True


def test_admin_stats_and_prompts(client, monkeypatch):
    monkeypatch.setattr(
        admin_router, "get_admin_stats", AsyncMock(return_value={"days": 7, "trend": []})
    )
    monkeypatch.setattr(
        admin_router, "list_prompts", AsyncMock(return_value=[{"version": "v1"}])
    )
    assert client.get("/admin/stats", headers=auth_headers()).json()["days"] == 7
    assert client.get("/prompts", headers=auth_headers()).json()["prompts"][0]["version"] == "v1"


def test_semantic_rebuild_endpoint(client, monkeypatch):
    fake_index = SimpleNamespace(products=[1, 2], rebuild=AsyncMock())
    monkeypatch.setattr(admin_router, "semantic_index", fake_index)
    response = client.post("/admin/semantic/rebuild", headers=auth_headers())
    assert response.json() == {"success": True, "count": 2}


def test_login_endpoint(client, monkeypatch):
    from product_query_agent.api import auth as auth_module

    monkeypatch.setattr(auth_module, "load_demo_users", lambda: [
        auth_module.DemoUser(user_id="admin_001", password="secret", role="admin")
    ])
    ok = client.post("/auth/login", json={"user_id": "admin_001", "password": "secret"})
    bad = client.post("/auth/login", json={"user_id": "admin_001", "password": "wrong"})
    assert ok.status_code == 200
    assert ok.json()["token_type"] == "bearer"
    assert bad.status_code == 401


def test_validation_error_envelope(error_client):
    response = error_client.post(
        "/chat", json={"question": ""}, headers=auth_headers()
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-Id"]


def test_http_exception_envelope(error_client):
    response = error_client.get("/admin/stats")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "http_error"


def test_unhandled_exception_envelope(error_client, monkeypatch):
    async def fail(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(chat_router, "ask_async", fail)
    response = error_client.post(
        "/chat", json={"question": "库存？"}, headers=auth_headers()
    )
    assert response.status_code == 500
    body = response.json()["error"]
    assert body["code"] == "internal_error"
    assert body["message"] == "服务器内部错误"
    assert "boom" not in response.text

