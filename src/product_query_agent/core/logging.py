"""统一日志配置：主日志、业务审计日志、SQL 审计日志。

开启 ``LOG_JSON=true`` 时输出 JSON 行，便于日志系统采集；
默认输出易读文本格式。所有日志自动附带 request_id。
"""
import contextvars
import json
import logging
from datetime import datetime, timezone

from .config import settings

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)


def get_request_id() -> str | None:
    """返回当前请求 ID。"""
    return request_id_var.get()


class RequestIdFilter(logging.Filter):
    """把当前请求 ID 注入日志记录。"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        return True


class JsonFormatter(logging.Formatter):
    """JSON 行日志格式化器。"""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    """根据配置应用日志格式（在应用启动时调用）。"""
    formatter: logging.Formatter
    if settings.log_json:
        formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(request_id)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    root = logging.getLogger()
    root.setLevel(settings.log_level)
    for handler in root.handlers:
        handler.setFormatter(formatter)
        if not any(isinstance(f, RequestIdFilter) for f in handler.filters):
            handler.addFilter(RequestIdFilter())


logging.basicConfig(level=settings.log_level)
configure_logging()

logger = logging.getLogger("product_agent")
audit_logger = logging.getLogger("product_agent.audit")
sql_logger = logging.getLogger("product_agent.sql")
