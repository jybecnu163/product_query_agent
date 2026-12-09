"""用户上下文与权限。

通过 ContextVar 让工具函数无需改变签名即可感知当前用户，
避免把 user 参数暴露给 LLM 的工具 schema。
"""
import contextvars
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class UserContext:
    """当前会话的用户上下文。"""

    user_id: str
    role: str = "user"
    allowed_prefixes: List[str] = field(default_factory=list)

    def can_access(self, product_name: str) -> bool:
        """判断当前用户是否可访问指定产品。"""
        if self.role == "admin":
            return True
        if not self.allowed_prefixes:
            return False
        return any(product_name.startswith(p) for p in self.allowed_prefixes)


current_user: contextvars.ContextVar[Optional[UserContext]] = contextvars.ContextVar(
    "current_user", default=None
)


def get_current_user() -> UserContext:
    """取当前用户；未设置时返回匿名上下文。"""
    return current_user.get() or UserContext(user_id="anonymous")
