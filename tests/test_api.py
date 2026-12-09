import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from product_query_agent.api import app as app_module
from product_query_agent.api.auth import create_access_token
from product_query_agent.api.routers import chat as chat_router
from product_query_agent.core.security import UserContext


async def _noop_task():
    await asyncio.sleep(3600)


def auth_headers(role: str = "admin", user_id: str = "admin_001") -> dict:
    token = create_access_token(UserContext(user_id=user_id, role=role))
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(app_module, "semantic_index", AsyncMock())
    monkeypatch.setattr(app_module, "stock_monitor_task", _noop_task)
    monkeypatch.setattr(app_module, "semantic_rebuild_task", _noop_task)
    app = app_module.create_app()
    with TestClient(app) as test_client:
        yield test_client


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
