"""认证路由：签发服务端 JWT。"""
from fastapi import APIRouter, HTTPException, status

from ..auth import LoginRequest, TokenResponse, authenticate, create_access_token
from ...core.security import UserContext

router = APIRouter()


@router.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest) -> TokenResponse:
    user = authenticate(body.user_id, body.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="用户 ID 或密码错误"
        )

    token = create_access_token(
        UserContext(
            user_id=user.user_id,
            role=user.role,
            allowed_prefixes=user.allowed_prefixes,
        )
    )
    return TokenResponse(access_token=token)
