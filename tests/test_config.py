import pytest
from pydantic import ValidationError

from product_query_agent.core.config import DEFAULT_ENV_FILE, Settings, settings


def test_default_env_file_exists():
    assert DEFAULT_ENV_FILE.is_file()
    assert isinstance(settings, Settings)


def test_settings_load_from_env_file(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DB_URL=mysql+aiomysql://user:pwd@db-host:3306/shop?charset=utf8mb4\n"
        "CACHE_TTL=42\n"
        "ENABLE_PROMETHEUS=true\n",
        encoding="utf-8",
    )

    loaded = Settings(_env_file=env_file)
    assert loaded.db_url.endswith("@db-host:3306/shop?charset=utf8mb4")
    assert loaded.cache_ttl == 42
    assert loaded.enable_prometheus is True


def test_db_url_is_required(monkeypatch, tmp_path):
    monkeypatch.delenv("DB_URL", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("CACHE_TTL=1\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        Settings(_env_file=env_file)


def test_environment_variable_overrides_env_file(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DB_URL=mysql+aiomysql://user:pwd@db-host:3306/shop\nCACHE_TTL=42\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CACHE_TTL", "99")

    assert Settings(_env_file=env_file).cache_ttl == 99
