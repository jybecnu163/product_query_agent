"""用户反馈路由。"""
from fastapi import APIRouter, Request

from ..schemas import FeedbackRequest, FeedbackResponse
from ...repositories.query_log import record_feedback

router = APIRouter()


@router.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(request: Request, body: FeedbackRequest) -> FeedbackResponse:
    if body.rating not in (1, -1):
        return FeedbackResponse(success=False, message="rating 必须是 1 或 -1")

    success = await record_feedback(
        thread_id=body.thread_id,
        user_id=request.headers.get("X-User-Id", "anonymous"),
        question=body.question,
        answer=body.answer,
        rating=body.rating,
        comment=body.comment,
        tool_calls=body.tool_calls,
        prompt_version=body.prompt_version,
    )
    return FeedbackResponse(success=success)
