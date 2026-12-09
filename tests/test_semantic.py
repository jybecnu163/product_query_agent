import asyncio
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from product_query_agent.infra import semantic as semantic_module
from product_query_agent.infra.semantic import ProductSemanticIndex


class FakeModel:
    encode_calls = 0

    def __init__(self, name):
        self.name = name

    def encode(self, texts, normalize_embeddings, show_progress_bar):
        FakeModel.encode_calls += 1
        if len(texts) == 1 and isinstance(texts[0], str) and " " not in texts[0]:
            return np.array([[1.0, 0.0]])
        return np.array([[1.0, 0.0], [0.0, 1.0]])


class FakeResult:
    def fetchall(self):
        return [
            (1, "MacBook Pro", 5, 100.0),
            (2, "iPhone 15", 50, 10.0),
        ]


class FakeConnection:
    async def execute(self, *args, **kwargs):
        return FakeResult()


class FakeContext:
    async def __aenter__(self):
        return FakeConnection()

    async def __aexit__(self, *args):
        return False


class FakeEngine:
    def connect(self):
        return FakeContext()


@pytest.fixture(autouse=True)
def fake_sentence_transformer(monkeypatch, tmp_path):
    fake_module = SimpleNamespace(SentenceTransformer=FakeModel)
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake_module)
    monkeypatch.setattr(semantic_module, "get_engine", lambda: FakeEngine())
    monkeypatch.setattr(semantic_module.settings, "semantic_min_score", 0.0)
    monkeypatch.setattr(
        semantic_module.settings, "semantic_index_path", str(tmp_path / "index.npz")
    )
    FakeModel.encode_calls = 0


def test_make_text_contains_price_and_stock():
    text = ProductSemanticIndex._make_text("iPhone", 100.0, 2)
    assert "iPhone" in text
    assert "100.0元" in text
    assert "库存紧张" in text


async def test_rebuild_and_search():
    index = ProductSemanticIndex()
    await index.rebuild()
    assert len(index.products) == 2
    assert index.vectors.shape == (2, 2)

    results = index.search("MacBook", top_k=2)
    assert len(results) == 2
    assert results[0]["name"] == "MacBook Pro"
    assert results[0]["score"] > results[1]["score"]


async def test_rebuild_reuses_persisted_index():
    first = ProductSemanticIndex()
    await first.rebuild()
    assert FakeModel.encode_calls == 1
    assert first.index_path.exists()

    second = ProductSemanticIndex()
    await second.rebuild()
    assert FakeModel.encode_calls == 1
    assert len(second.products) == 2

    await second.rebuild(force=True)
    assert FakeModel.encode_calls == 2


async def test_search_returns_empty_without_index():
    index = ProductSemanticIndex()
    index.model = FakeModel("fake")
    assert index.search("任意") == []


async def test_rebuild_handles_database_failure(monkeypatch):
    class BrokenEngine:
        def connect(self):
            raise RuntimeError("db down")

    monkeypatch.setattr(semantic_module, "get_engine", lambda: BrokenEngine())
    index = ProductSemanticIndex()
    await index.rebuild()
    assert index.products == []


async def test_semantic_rebuild_task_cancelled(monkeypatch):
    async def no_sleep(seconds):
        raise asyncio.CancelledError()

    monkeypatch.setattr(semantic_module.asyncio, "sleep", no_sleep)
    with pytest.raises(asyncio.CancelledError):
        await semantic_module.semantic_rebuild_task()
