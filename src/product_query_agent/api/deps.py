"""依赖注入：从请求提取用户上下文。"""
from fastapi import Request

from ..core.security import UserContext
from .schemas import ChatRequest


def extract_user(request: Request, body: ChatRequest) -> UserContext:
    """从 X-User-Id 头读取用户 ID。

    注意：该方式仅用于本地演示。生产环境应改为从 JWT / Session 解析，
    且角色与允许前缀不能由客户端自带。
    """
    return UserContext(
        user_id=request.headers.get("X-User-Id", "anonymous"),
        role=body.role,
        allowed_prefixes=body.allowed_prefixes,
    )
