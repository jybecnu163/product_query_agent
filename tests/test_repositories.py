from types import SimpleNamespace

import pytest
from sqlalchemy.exc import SQLAlchemyError

from product_query_agent.repositories import product as product_repo
from product_query_agent.repositories import query_log as log_repo
from product_query_agent.repositories import stats as stats_repo


class FakeResult:
    def __init__(self, rows=None, keys=None, first=None):
        self.rows = rows or []
        self._keys = keys or []
        self._first = first

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self._first

    def keys(self):
        return self._keys


class FakeConnection:
    def __init__(self, results):
        self.results = list(results)

    async def execute(self, *args, **kwargs):
        return self.results.pop(0)


class FakeContext:
    def __init__(self, results):
        self.results = results

    async def __aenter__(self):
        return FakeConnection(self.results)

    async def __aexit__(self, *args):
        return False


class FakeEngine:
    def __init__(self, results):
        self.results = results

    def connect(self):
        return FakeContext(self.results)

    def begin(self):
        return FakeContext(self.results)


@pytest.fixture(autouse=True)
def patch_engine(monkeypatch):
    def set_results(monkeypatch, target, results):
        monkeypatch.setattr(target, "get_engine", lambda: FakeEngine(results))

    yield set_results


async def test_fetch_active_products_serializes_rows(monkeypatch, patch_engine):
    rows = [(1, "iPhone", 5, 10.5, None, None, 1)]
    patch_engine(monkeypatch, product_repo, [FakeResult(rows=rows)])
    result = await product_repo.fetch_active_products("iPhone")
    assert result[0]["name"] == "iPhone"
    assert result[0]["price"] == 10.5


async def test_execute_readonly_sql(monkeypatch, patch_engine):
    patch_engine(
        monkeypatch, product_repo,
        [FakeResult(rows=[("MacBook", 7)], keys=["name", "stock"])],
    )
    assert await product_repo.execute_readonly_sql("SELECT 1") == [
        {"name": "MacBook", "stock": 7}
    ]


async def test_fetch_low_stock_products(monkeypatch, patch_engine):
    patch_engine(monkeypatch, product_repo, [FakeResult(rows=[(1, "iPhone", 2)])])
    assert await product_repo.fetch_low_stock_products(5) == [(1, "iPhone", 2)]


async def test_safe_fetch_active_products_handles_error(monkeypatch):
    class BrokenEngine:
        def connect(self):
            raise SQLAlchemyError("db down")

    monkeypatch.setattr(product_repo, "get_engine", lambda: BrokenEngine())
    rows, error = await product_repo.safe_fetch_active_products("x")
    assert rows == []
    assert error is not None


async def test_log_query_and_feedback_are_best_effort(monkeypatch, patch_engine):
    patch_engine(monkeypatch, log_repo, [FakeResult(), FakeResult()])
    await log_repo.log_query("t", "u", "q", ["tool"], 10, "ok", False, "v1")
    assert await log_repo.record_feedback("t", "u", "q", "a", 1) is True


async def test_log_query_failure_does_not_raise(monkeypatch):
    class BrokenEngine:
        def begin(self):
            raise RuntimeError("db down")

    monkeypatch.setattr(log_repo, "get_engine", lambda: BrokenEngine())
    await log_repo.log_query("t", "u", "q", [], 0, "ok", False)
    assert await log_repo.record_feedback("t", "u", "q", "a", 1) is False


def _row(mapping):
    return SimpleNamespace(_mapping=mapping)


async def test_admin_stats_aggregates_all_sections(monkeypatch, patch_engine):
    results = [
        FakeResult(rows=[_row({"d": "2026-12-09", "ok_cnt": 2, "err_cnt": 1})]),
        FakeResult(rows=[_row({"question": "库存", "cnt": 3})]),
        FakeResult(rows=[('["flexible_query"]',)]),
        FakeResult(first=(2, 1, 3)),
        FakeResult(rows=[_row({"question": "q", "comment": "差", "created_at": None})]),
    ]
    patch_engine(monkeypatch, stats_repo, results)

    data = await stats_repo.get_admin_stats(7)
    assert data["trend"][0]["ok_cnt"] == 2
    assert data["top_questions"][0]["cnt"] == 3
    assert data["tools_usage"]["flexible_query"] == 1
    assert data["feedback"]["good_rate"] == "66.7%"
    assert len(data["bad_cases"]) == 1
