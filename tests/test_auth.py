import asyncio
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from product_query_agent.api import app as app_module
from product_query_agent.api.auth import authenticate, create_access_token, decode_access_token
from product_query_agent.core.config import settings
from product_query_agent.core.security import UserContext

DEMO_USERS = json.dumps([
    {
        "user_id": "admin_001", "password": "admin123",
        "role": "admin", "allowed_prefixes": [],
    },
    {
        "user_id": "user_mac_001", "password": "user123",
        "role": "user", "allowed_prefixes": ["MacBook", "iPad"],
    },
])


async def _noop_task():
    await asyncio.sleep(3600)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "demo_users", DEMO_USERS)
    monkeypatch.setattr(app_module, "semantic_index", AsyncMock())
    monkeypatch.setattr(app_module, "stock_monitor_task", _noop_task)
    monkeypatch.setattr(app_module, "semantic_rebuild_task", _noop_task)
    app = app_module.create_app()
    with TestClient(app) as test_client:
        yield test_client


def test_authenticate_uses_password_and_returns_role(monkeypatch):
    monkeypatch.setattr(settings, "demo_users", DEMO_USERS)
    user = authenticate("user_mac_001", "user123")
    assert user is not None
    assert user.role == "user"
    assert user.allowed_prefixes == ["MacBook", "iPad"]
    assert authenticate("user_mac_001", "wrong") is None


def test_login_endpoint_issues_token(client):
    response = client.post("/auth/login", json={
        "user_id": "user_mac_001", "password": "user123",
    })
    assert response.status_code == 200
    token = response.json()["access_token"]
    user = decode_access_token(token)
    assert user.user_id == "user_mac_001"
    assert user.allowed_prefixes == ["MacBook", "iPad"]


def test_login_rejects_bad_password(client):
    response = client.post("/auth/login", json={
        "user_id": "admin_001", "password": "wrong",
    })
    assert response.status_code == 401


def test_expired_token_is_rejected():
    payload = {
        "sub": "admin_001", "role": "admin",
        "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    with pytest.raises(HTTPException):
        decode_access_token(token)


def test_token_signed_with_other_secret_is_rejected():
    payload = {
        "sub": "attacker", "role": "admin",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    token = jwt.encode(payload, "another-secret-for-negative-test-32b", algorithm="HS256")
    with pytest.raises(HTTPException):
        decode_access_token(token)


def test_create_access_token_roundtrip():
    original = UserContext(user_id="u1", role="user", allowed_prefixes=["MacBook"])
    restored = decode_access_token(create_access_token(original))
    assert restored == original
