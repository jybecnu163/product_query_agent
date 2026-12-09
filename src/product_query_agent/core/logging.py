"""统一日志配置：主日志、业务审计日志、SQL 审计日志。"""
import logging

from .config import settings

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger("product_agent")
audit_logger = logging.getLogger("product_agent.audit")
sql_logger = logging.getLogger("product_agent.sql")
