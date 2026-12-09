"""依赖注入：统一暴露认证相关依赖。"""
from ..core.security import UserContext
from .auth import get_authenticated_user, require_admin

__all__ = ["UserContext", "get_authenticated_user", "require_admin"]
