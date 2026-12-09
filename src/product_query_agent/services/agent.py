"""Agent 调用编排：限流、写意图拦截、用户上下文、审计与流式事件。"""
import time
from collections.abc import AsyncIterator

from langchain_core.messages import HumanMessage, SystemMessage

from ..core.constants import NODE_LABELS, WRITE_INTENT_PATTERN, WRITE_REJECT_MESSAGE
from ..core.logging import get_request_id, logger
from ..core.security import UserContext, current_user
from ..infra.metrics import metrics
from ..infra.ratelimit import get_bucket
from ..repositories.prompt import get_prompt
from ..repositories.query_log import log_query
from .agent_graph import graph


async def ask_async(
    question: str,
    user: UserContext,
    thread_id: str = "default",
    prompt_version: str | None = None,
    verbose: bool = False,
) -> str:
    """异步执行一次对话（含限流、上下文、写意图拦截与日志）。"""
    start_ts = time.monotonic()
    tools_used: list[str] = []

    if WRITE_INTENT_PATTERN.search(question):
        logger.warning("检测到写操作意图，已拦截 user=%s", user.user_id)
        await log_query(thread_id, user.user_id, question, [], 0, "write_rejected", False)
        return WRITE_REJECT_MESSAGE

    if not await get_bucket(user.user_id).acquire(timeout=0):
        metrics.record_rate_limited()
        await log_query(thread_id, user.user_id, question, [], 0, "rate_limited", False)
        return "请求过于频繁，请稍后再试。"

    metrics.change_active_requests(1)
    token = current_user.set(user)
    try:
        prompt = await get_prompt(prompt_version)
        result = await graph.ainvoke(
            {"messages": [SystemMessage(content=prompt), HumanMessage(content=question)]},
            config={"configurable": {"thread_id": thread_id}},
        )

        for message in result["messages"]:
            if getattr(message, "tool_calls", None):
                tools_used.extend(call["name"] for call in message.tool_calls)

        answer = result["messages"][-1].content
        duration_ms = int((time.monotonic() - start_ts) * 1000)
        await log_query(
            thread_id, user.user_id, question, tools_used, duration_ms,
            "ok", False, prompt_version,
        )

        if verbose:
            print("\n--- 完整消息链 ---")
            for message in result["messages"]:
                print(f"[{message.type}] {str(message.content)[:200]}")
        return answer
    except Exception as exc:  # noqa: BLE001 - Agent 异常转为友好结果
        duration_ms = int((time.monotonic() - start_ts) * 1000)
        await log_query(
            thread_id, user.user_id, question, tools_used, duration_ms,
            "error", False, prompt_version,
        )
        logger.exception("ask_async 异常：%s", exc)
        return f"抱歉，处理请求时发生错误：{exc}"
    finally:
        current_user.reset(token)
        metrics.change_active_requests(-1)


async def ask_stream(
    question: str,
    user: UserContext,
    thread_id: str = "default",
) -> AsyncIterator[str]:
    """异步流式执行，逐 token 返回（用于 SSE）。"""
    if WRITE_INTENT_PATTERN.search(question):
        yield WRITE_REJECT_MESSAGE
        return

    if not await get_bucket(user.user_id).acquire(timeout=0):
        metrics.record_rate_limited()
        yield "[限流] 请求过于频繁，请稍后再试。"
        return

    token = current_user.set(user)
    try:
        async for event in graph.astream_events(
            {"messages": [HumanMessage(content=question)]},
            config={"configurable": {"thread_id": thread_id}},
            version="v2",
        ):
            if event.get("event") == "on_chat_model_stream":
                chunk = event.get("data", {}).get("chunk")
                if chunk and getattr(chunk, "content", None):
                    yield chunk.content
    finally:
        current_user.reset(token)


async def ask_stream_with_thinking(
    question: str,
    user: UserContext,
    thread_id: str = "default",
) -> AsyncIterator[dict]:
    """带思考过程的流式执行，产出结构化事件供前端按 type 渲染。"""
    if WRITE_INTENT_PATTERN.search(question):
        yield {"type": "thinking", "content": "检测到写操作意图"}
        yield {"type": "token", "content": WRITE_REJECT_MESSAGE}
        yield {"type": "done", "request_id": get_request_id()}
        return

    if not await get_bucket(user.user_id).acquire(timeout=0):
        metrics.record_rate_limited()
        yield {"type": "thinking", "content": "触发限流"}
        yield {"type": "token", "content": "请求过于频繁，请稍后再试。"}
        yield {"type": "done", "request_id": get_request_id()}
        return

    token = current_user.set(user)
    try:
        async for event in graph.astream_events(
            {"messages": [HumanMessage(content=question)]},
            config={"configurable": {"thread_id": thread_id}},
            version="v2",
        ):
            kind = event.get("event")
            name = event.get("name", "")
            node = event.get("metadata", {}).get("langgraph_node", "")

            if kind == "on_chain_start" and node in NODE_LABELS:
                if name in NODE_LABELS or name == node:
                    yield {"type": "node_start", "node": node, "label": NODE_LABELS[node]}

            elif kind == "on_chat_model_start":
                if node == "agent":
                    yield {"type": "thinking", "content": "正在分析问题..."}

            elif kind == "on_chat_model_stream":
                chunk = event.get("data", {}).get("chunk")
                if not chunk:
                    continue
                reasoning = getattr(chunk, "additional_kwargs", {}).get("reasoning_content")
                if reasoning:
                    yield {"type": "thinking", "content": reasoning}

                content = getattr(chunk, "content", None)
                if content:
                    if node == "agent":
                        yield {"type": "token", "content": content}
                    elif node in ("summarize", "decompose"):
                        yield {"type": "thinking", "content": content}

            elif kind == "on_tool_start":
                yield {
                    "type": "tool_start",
                    "name": name,
                    "input": event.get("data", {}).get("input", {}),
                }

            elif kind == "on_tool_end":
                output = str(event.get("data", {}).get("output", ""))
                if len(output) > 1500:
                    output = output[:1500] + "...（已截断）"
                yield {"type": "tool_end", "name": name, "output": output}

            elif kind == "on_chain_end" and node in NODE_LABELS and (
                    name in NODE_LABELS or name == node):
                yield {"type": "node_end", "node": node}

        yield {"type": "done", "request_id": get_request_id()}
    except Exception as exc:  # noqa: BLE001 - Agent 异常转为友好结果
        logger.exception("流式执行异常：%s", exc)
        yield {"type": "error", "content": str(exc), "request_id": get_request_id()}
    finally:
        current_user.reset(token)
