"""HTTP 请求模型。"""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """聊天请求。role / allowed_prefixes 仅用于本地演示的权限模拟。"""

    question: str = Field(min_length=1)
    thread_id: str = "default"
    role: str = "user"
    allowed_prefixes: List[str] = Field(default_factory=list)


class FeedbackRequest(BaseModel):
    """反馈请求。"""

    thread_id: str
    question: str
    answer: str
    rating: int
    comment: Optional[str] = None
    tool_calls: List[str] = Field(default_factory=list)
    prompt_version: Optional[str] = None


class FeedbackResponse(BaseModel):
    success: bool
    message: Optional[str] = None


class RebuildResponse(BaseModel):
    success: bool
    count: int
