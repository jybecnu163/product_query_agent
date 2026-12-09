"""服务端认证：JWT 签发、校验与角色依赖。

身份、角色与权限前缀全部来自服务端签发的 token，客户端无法自带。
"""
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import List

import jwt
from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, ValidationError

from ..core.config import settings
from ..core.logging import logger
from ..core.security import UserContext


class DemoUser(BaseModel):
    """用于本地演示的用户定义，来自 DEMO_USERS 环境变量。"""

    user_id: str
    password: str
    role: str = "user"
    allowed_prefixes: List[str] = Field(default_factory=list)


class LoginRequest(BaseModel):
    user_id: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


def load_demo_users() -> list[DemoUser]:
    """从配置解析演示用户；配置错误时返回空列表并告警。"""
    try:
        raw = json.loads(settings.demo_users or "[]")
        return [DemoUser.model_validate(item) for item in raw]
    except (ValueError, TypeError, ValidationError) as exc:
        logger.warning("DEMO_USERS 配置无效，演示登录不可用：%s", exc)
        return []


def authenticate(user_id: str, password: str) -> DemoUser | None:
    """校验演示用户密码，使用常量时间比较。"""
    for user in load_demo_users():
        if user.user_id == user_id and secrets.compare_digest(user.password, password):
            return user
    return None


def create_access_token(user: UserContext) -> str:
    """签发 JWT。"""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.user_id,
        "role": user.role,
        "prefixes": user.allowed_prefixes,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> UserContext:
    """校验 JWT 并还原用户上下文。"""
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效或过期的凭证",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="凭证缺少用户标识")

    return UserContext(
        user_id=user_id,
        role=payload.get("role", "user"),
        allowed_prefixes=payload.get("prefixes") or [],
    )


def get_authenticated_user(request: Request) -> UserContext:
    """从 Authorization: Bearer <token> 解析当前用户。"""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少 Bearer 凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_access_token(token)


def require_admin(user: UserContext = Depends(get_authenticated_user)) -> UserContext:
    """要求当前用户为管理员。"""
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return user
