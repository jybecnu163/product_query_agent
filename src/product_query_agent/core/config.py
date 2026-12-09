"""应用配置。

统一使用 pydantic-settings 从环境变量 / .env 文件读取配置。
所有业务模块只依赖 ``settings``，便于测试和部署。
"""
import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# src/product_query_agent/core/config.py → 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """应用设置。字段名大小写不敏感，对应同名环境变量。"""

    model_config = SettingsConfigDict(
        # 使用项目根目录下的 .env，避免启动目录不同导致读不到配置；
        # 可用 ENV_FILE 环境变量或 Settings(_env_file=...) 覆盖。
        env_file=os.getenv("ENV_FILE", str(DEFAULT_ENV_FILE)),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 数据库：必填，来自 .env 或环境变量，不在代码中保留明文凭据
    db_url: str
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # 缓存
    redis_url: str = "redis://localhost:6379/0"
    cache_ttl: int = 60

    # 会话 Checkpointer：memory 或 redis
    checkpointer_backend: str = "memory"

    # 限流
    rate_limit_rps: float = 5
    rate_limit_burst: int = 10
    # 限流后端：memory（单机）或 redis（多实例共享）
    ratelimit_backend: str = "memory"

    # 后台任务
    low_stock_threshold: int = 5
    stock_monitor_interval: int = 60
    # 库存告警 Webhook，留空则只记录日志
    alert_webhook_url: str = ""
    alert_webhook_type: str = "wecom"
    alert_dedup_ttl: int = 86400

    # LLM
    ollama_host: str = "127.0.0.1"
    ollama_port: int = 11434
    ollama_model: str = "llama3.1:8b"

    # 指标
    enable_prometheus: bool = False
    prometheus_port: int = 9090

    # 语义搜索
    semantic_model: str = "all-MiniLM-L6-v2"
    semantic_rebuild_interval: int = 300
    semantic_min_score: float = 0.3
    semantic_index_path: str = "data/semantic_index.npz"

    # Prompt / 会话
    default_prompt_version: str = "v1"
    prompt_cache_ttl: int = 300
    summarize_threshold: int = 20
    keep_recent: int = 6

    # 认证（JWT）
    jwt_secret: str = "dev-only-secret-change-me-32bytes-min"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 60
    # 演示用户：JSON 数组，元素含 user_id/password/role/allowed_prefixes
    demo_users: str = "[]"

    # 日志与模型下载地址
    log_level: str = "INFO"
    log_json: bool = False
    hf_endpoint: str = "https://hf-mirror.com"
    hf_offline: bool = True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """返回全局设置（带缓存，测试中可 clear_cache 后重载）。"""
    return Settings()


settings = get_settings()

# 兼容旧代码的常量别名；新代码请直接使用 settings.xxx。
DB_URL = settings.db_url
REDIS_URL = settings.redis_url
CACHE_TTL = settings.cache_ttl
RATE_LIMIT_RPS = settings.rate_limit_rps
RATE_LIMIT_BURST = settings.rate_limit_burst
LOW_STOCK_THRESHOLD = settings.low_stock_threshold
OLLAMA_HOST = settings.ollama_host
OLLAMA_PORT = settings.ollama_port
OLLAMA_MODEL = settings.ollama_model
ENABLE_PROMETHEUS = settings.enable_prometheus
PROMETHEUS_PORT = settings.prometheus_port
SEMANTIC_MODEL_NAME = settings.semantic_model
SEMANTIC_REBUILD_INTERVAL = settings.semantic_rebuild_interval
SEMANTIC_MIN_SCORE = settings.semantic_min_score
DEFAULT_PROMPT_VERSION = settings.default_prompt_version
SUMMARIZE_THRESHOLD = settings.summarize_threshold
KEEP_RECENT = settings.keep_recent
