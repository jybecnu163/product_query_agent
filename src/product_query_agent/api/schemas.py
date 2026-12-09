"""HTTP 请求模型。"""

from typing import Any

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """聊天请求。身份与权限由服务端 JWT 决定，客户端不得携带。"""

    question: str = Field(min_length=1)
    thread_id: str = "default"


class FeedbackRequest(BaseModel):
    """反馈请求。"""

    thread_id: str
    question: str
    answer: str
    rating: int
    comment: str | None = None
    tool_calls: list[str] = Field(default_factory=list)
    prompt_version: str | None = None


class FeedbackResponse(BaseModel):
    success: bool
    message: str | None = None


class RebuildResponse(BaseModel):
    success: bool
    count: int


class ChatResponse(BaseModel):
    """普通查询响应。"""

    answer: str
    user_id: str
    thread_id: str


class ProductListResponse(BaseModel):
    """产品列表响应。"""

    found: bool
    products: list[dict] = Field(default_factory=list)
    from_cache: bool | None = None
    message: str | None = None


class ErrorDetail(BaseModel):
    """统一错误体。"""

    code: str
    message: str
    request_id: str | None = None
    details: Any | None = None


class ErrorResponse(BaseModel):
    """所有 4xx/5xx 响应的统一结构。"""

    error: ErrorDetail
