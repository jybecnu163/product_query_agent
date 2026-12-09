import pytest

from product_query_agent.core.config import settings
from product_query_agent.core.constants import FALLBACK_SYSTEM_PROMPT
from product_query_agent.repositories import prompt as prompt_repo


class FakeResult:
    def __init__(self, content: str | None):
        self.content = content

    def fetchone(self):
        return (self.content,) if self.content else None


class FakeConnection:
    def __init__(self, content: str | None):
        self.content = content

    async def execute(self, *args, **kwargs):
        return FakeResult(self.content)


class FakeConnectContext:
    def __init__(self, content: str | None):
        self.content = content

    async def __aenter__(self):
        return FakeConnection(self.content)

    async def __aexit__(self, *args):
        return False


class FakeEngine:
    def __init__(self, content: str | None):
        self.content = content

    def connect(self):
        return FakeConnectContext(self.content)


@pytest.fixture(autouse=True)
def reset_prompt_cache(monkeypatch):
    monkeypatch.setattr(prompt_repo, "_prompt_cache", {})
    monkeypatch.setattr(settings, "prompt_cache_ttl", 60)
    yield
    monkeypatch.setattr(prompt_repo, "_prompt_cache", {})


async def test_get_prompt_reads_database_and_caches(monkeypatch):
    monkeypatch.setattr(prompt_repo, "get_engine", lambda: FakeEngine("来自数据库"))
    assert await prompt_repo.get_prompt("v1") == "来自数据库"
    assert "v1" in prompt_repo._prompt_cache

    monkeypatch.setattr(prompt_repo, "get_engine", lambda: FakeEngine("新内容"))
    assert await prompt_repo.get_prompt("v1") == "来自数据库"


async def test_get_prompt_cache_expires(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(prompt_repo.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(prompt_repo, "get_engine", lambda: FakeEngine("旧内容"))

    assert await prompt_repo.get_prompt("v1") == "旧内容"
    clock[0] += 61
    monkeypatch.setattr(prompt_repo, "get_engine", lambda: FakeEngine("新内容"))
    assert await prompt_repo.get_prompt("v1") == "新内容"


async def test_get_prompt_falls_back_when_missing(monkeypatch):
    monkeypatch.setattr(prompt_repo, "get_engine", lambda: FakeEngine(None))
    assert await prompt_repo.get_prompt("missing") == FALLBACK_SYSTEM_PROMPT


def test_clear_prompt_cache():
    prompt_repo._prompt_cache["v1"] = ("x", 999.0)
    prompt_repo.clear_prompt_cache("v1")
    assert "v1" not in prompt_repo._prompt_cache

    prompt_repo._prompt_cache["v2"] = ("y", 999.0)
    prompt_repo.clear_prompt_cache()
    assert prompt_repo._prompt_cache == {}
