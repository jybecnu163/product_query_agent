"""HTTP 请求模型。"""
from typing import List, Optional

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
    comment: Optional[str] = None
    tool_calls: List[str] = Field(default_factory=list)
    prompt_version: Optional[str] = None


class FeedbackResponse(BaseModel):
    success: bool
    message: Optional[str] = None


class RebuildResponse(BaseModel):
    success: bool
    count: int
