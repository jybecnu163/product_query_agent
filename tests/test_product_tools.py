import json
from unittest.mock import AsyncMock

import pytest

from product_query_agent.core.security import UserContext
from product_query_agent.services import product_tools as tools_module


class FakeCache:
    def __init__(self, initial: dict | None = None):
        self.store = initial or {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value


@pytest.fixture
def admin():
    return UserContext(user_id="admin", role="admin")


@pytest.fixture
def limited():
    return UserContext(user_id="u1", role="user", allowed_prefixes=["MacBook"])


@pytest.fixture
def user(limited):
    return limited


@pytest.fixture(autouse=True)
def patch_dependencies(monkeypatch):
    monkeypatch.setattr(tools_module, "get_cache", AsyncMock(return_value=FakeCache()))
    monkeypatch.setattr(tools_module, "safe_fetch_active_products", AsyncMock(return_value=([], None)))
    monkeypatch.setattr(tools_module, "log_query", AsyncMock())
    monkeypatch.setattr(tools_module, "run_flexible_query", AsyncMock(return_value='{"sql":"SELECT 1"}'))
    for name in ("record_cache", "record_query", "record_permission_denied"):
        monkeypatch.setattr(tools_module.metrics, name, lambda *a, **kw: None)


def _products():
    return [
        {"id": 1, "name": "MacBook Pro", "stock": 8, "price": 12000.0},
        {"id": 2, "name": "iPhone 15", "stock": 30, "price": 5999.0},
    ]


async def test_query_active_product_cache_hit(admin, monkeypatch):
    cached = json.dumps({"found": True, "products": [{"name": "iPhone"}]})
    cache = FakeCache({"key": cached})
    monkeypatch.setattr(tools_module, "get_cache", AsyncMock(return_value=cache))
    monkeypatch.setattr(tools_module, "make_cache_key", lambda *a: "key")
    monkeypatch.setattr(tools_module, "get_current_user", lambda: admin)

    result = json.loads(await tools_module.query_active_product.ainvoke({"name": "iPhone"}))
    assert result["from_cache"] is True


async def test_query_active_product_success_and_permission_filter(monkeypatch, limited):
    monkeypatch.setattr(tools_module, "get_current_user", lambda: limited)
    monkeypatch.setattr(
        tools_module,
        "safe_fetch_active_products",
        AsyncMock(return_value=(
            [
                {"id": 1, "name": "MacBook Pro", "stock": 5, "price": 100},
                {"id": 2, "name": "iPhone 15", "stock": 9, "price": 200},
            ],
            None,
        )),
    )
    result = json.loads(await tools_module.query_active_product.ainvoke({"name": ""}))
    assert result["found"] is True
    assert all(p["name"].startswith("MacBook") for p in result["products"])


async def test_query_active_product_denied_and_not_found(monkeypatch, limited):
    monkeypatch.setattr(tools_module, "get_current_user", lambda: limited)
    monkeypatch.setattr(
        tools_module, "safe_fetch_active_products",
        AsyncMock(return_value=([{"id": 1, "name": "iPhone 15", "stock": 1, "price": 1}], None)),
    )
    denied = json.loads(await tools_module.query_active_product.ainvoke({"name": "iPhone"}))
    assert denied["found"] is False
    assert "没有权限" in denied["message"]

    monkeypatch.setattr(
        tools_module, "safe_fetch_active_products", AsyncMock(return_value=([], None))
    )
    missing = json.loads(await tools_module.query_active_product.ainvoke({"name": "iPad"}))
    assert "未找到" in missing["message"]


async def test_query_active_product_database_error(monkeypatch):
    user = UserContext(user_id="u", role="admin")
    monkeypatch.setattr(tools_module, "get_current_user", lambda: user)
    monkeypatch.setattr(
        tools_module, "safe_fetch_active_products",
        AsyncMock(return_value=([], "数据库查询出错")),
    )
    result = json.loads(await tools_module.query_active_product.ainvoke({"name": "x"}))
    assert result["found"] is False
    assert "数据库" in result["message"]


async def test_batch_and_compare(monkeypatch, user):
    monkeypatch.setattr(tools_module, "get_current_user", lambda: user)

    async def fake_invoke(args):
        return json.dumps({
            "found": True,
            "products": [{"name": args["name"], "price": 10, "stock": 5}],
        })

    class FakeTool:
        ainvoke = staticmethod(fake_invoke)

    monkeypatch.setattr(tools_module, "query_active_product", FakeTool())
    batch = json.loads(await tools_module.query_products_batch.ainvoke({"names": "A, B,,"}))
    assert set(batch) == {"A", "B"}

    comparison = json.loads(await tools_module.compare_products.ainvoke({"names": ["A", "B"]}))
    assert comparison["summary"]["cheapest"] == "A"


async def test_flexible_query_delegates(monkeypatch, user):
    monkeypatch.setattr(tools_module, "get_current_user", lambda: user)
    monkeypatch.setattr(
        tools_module, "run_flexible_query", AsyncMock(return_value='{"sql":"SELECT 1"}')
    )
    assert await tools_module.flexible_query.ainvoke({"question": "库存"}) == '{"sql":"SELECT 1"}'


async def test_semantic_search(monkeypatch, user):
    monkeypatch.setattr(tools_module, "get_current_user", lambda: user)
    monkeypatch.setattr(
        tools_module.semantic_index, "search",
        lambda query, top_k=5: [
            {"id": 1, "name": "MacBook Pro", "stock": 3, "price": 10, "score": 0.9},
            {"id": 2, "name": "iPhone 15", "stock": 3, "price": 10, "score": 0.8},
        ],
    )
    monkeypatch.setattr(tools_module, "log_query", AsyncMock())

    result = json.loads(await tools_module.semantic_search_products.ainvoke({"query": "便宜"}))
    assert result["found"] is True
    assert len(result["products"]) == 1

    monkeypatch.setattr(tools_module.semantic_index, "search", lambda query, top_k=5: [])
    empty = json.loads(await tools_module.semantic_search_products.ainvoke({"query": "x"}))
    assert empty["found"] is False

    monkeypatch.setattr(
        tools_module, "get_current_user",
        lambda: UserContext(user_id="u", allowed_prefixes=[]),
    )
    monkeypatch.setattr(
        tools_module.semantic_index, "search",
        lambda query, top_k=5: [
            {"id": 1, "name": "iPhone", "stock": 1, "price": 1, "score": 0.9}
        ],
    )
    denied = json.loads(await tools_module.semantic_search_products.ainvoke({"query": "x"}))
    assert "无权" in denied["message"]
