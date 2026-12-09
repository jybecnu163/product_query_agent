"""用户反馈路由。"""
from fastapi import APIRouter, Depends

from ...core.security import UserContext
from ...repositories.query_log import record_feedback
from ..deps import get_authenticated_user
from ..schemas import FeedbackRequest, FeedbackResponse

router = APIRouter()


@router.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    body: FeedbackRequest, user: UserContext = Depends(get_authenticated_user)
) -> FeedbackResponse:
    if body.rating not in (1, -1):
        return FeedbackResponse(success=False, message="rating 必须是 1 或 -1")

    success = await record_feedback(
        thread_id=body.thread_id,
        user_id=user.user_id,
        question=body.question,
        answer=body.answer,
        rating=body.rating,
        comment=body.comment,
        tool_calls=body.tool_calls,
        prompt_version=body.prompt_version,
    )
    return FeedbackResponse(success=success)
