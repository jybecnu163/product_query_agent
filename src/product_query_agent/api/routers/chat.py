"""对话路由：普通查询、流式查询与 CSV 导出。"""
import csv
import io
import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ...core.security import UserContext, current_user
from ...services.agent import ask_async, ask_stream, ask_stream_with_thinking
from ...services.product_tools import query_active_product
from ..deps import get_authenticated_user
from ..schemas import ChatRequest, ChatResponse

logger = logging.getLogger("product_agent.api")
router = APIRouter()

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.post("/chat", response_model=ChatResponse, summary="普通查询")
async def chat(
    body: ChatRequest, user: UserContext = Depends(get_authenticated_user)
) -> ChatResponse:
    answer = await ask_async(body.question, user, thread_id=body.thread_id)
    return {"answer": answer, "user_id": user.user_id, "thread_id": body.thread_id}


@router.post("/chat/stream")
async def chat_stream(
    body: ChatRequest, user: UserContext = Depends(get_authenticated_user)
) -> StreamingResponse:
    async def generate():
        try:
            async for chunk in ask_stream(body.question, user, thread_id=body.thread_id):
                # SSE 规范：内容里的换行需要转义，否则会被解析成多个 data 行
                safe_chunk = chunk.replace("\n", "\\n")
                yield f"data: {safe_chunk}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as exc:
            logger.exception("SSE 流式错误")
            yield f"data: [ERROR] {exc}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/chat/stream_thinking")
async def chat_stream_thinking(
    body: ChatRequest, user: UserContext = Depends(get_authenticated_user)
) -> StreamingResponse:
    async def generate():
        try:
            async for event in ask_stream_with_thinking(
                body.question, user, thread_id=body.thread_id
            ):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            logger.exception("SSE 思考流错误")
            error = json.dumps({"type": "error", "content": str(exc)}, ensure_ascii=False)
            yield f"data: {error}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/chat/export", response_model=None)
async def chat_export(
    body: ChatRequest, user: UserContext = Depends(get_authenticated_user)
):
    """按产品名导出 CSV（不走 LLM，直接使用结构化查询）。"""
    token = current_user.set(user)
    try:
        raw = await query_active_product.ainvoke({"name": body.question})
    finally:
        current_user.reset(token)

    data = json.loads(raw)
    if not data.get("found"):
        return {"error": data.get("message")}

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["id", "name", "stock", "price"])
    writer.writeheader()
    for product in data["products"]:
        writer.writerow({key: product[key] for key in ["id", "name", "stock", "price"]})

    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="products.csv"'},
    )
