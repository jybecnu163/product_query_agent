"""LangGraph Agent 图定义与编译。

图结构：START → summarize → agent ⇄ tools → END
"""
import json
import re
from typing import Annotated

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

from ..core.config import settings
from ..core.constants import DECOMPOSE_PROMPT, SYSTEM_PROMPT
from ..core.logging import logger
from ..core.security import get_current_user
from ..infra.checkpointer import build_checkpointer
from ..infra.llm import raw_llm
from .product_tools import tools, tools_by_name
from .sql_generator import run_flexible_query

# 在图层绑定工具，避免 tools ↔ llm 循环依赖
llm = raw_llm.bind_tools(tools)


class ProductQueryState(TypedDict):
    """Agent 状态；messages 由 add_messages 自动追加。"""

    messages: Annotated[list, add_messages]


async def agent_node(state: ProductQueryState) -> dict:
    """调用 LLM 决定调工具还是直接回答。"""
    messages = list(state["messages"])
    if not messages or not isinstance(messages[0], SystemMessage):
        messages = [SystemMessage(content=SYSTEM_PROMPT)] + messages
    return {"messages": [await llm.ainvoke(messages)]}


async def tool_node(state: ProductQueryState) -> dict:
    """执行 LLM 请求的全部工具调用。"""
    outputs = []
    for call in state["messages"][-1].tool_calls:
        logger.info("调用工具 %s 参数=%s", call["name"], call["args"])
        tool_fn = tools_by_name.get(call["name"])
        if tool_fn is None:
            result = json.dumps({"error": f"未知工具 {call['name']}"}, ensure_ascii=False)
        else:
            result = await tool_fn.ainvoke(call["args"])
        outputs.append(ToolMessage(content=result, tool_call_id=call["id"]))
    return {"messages": outputs}


def should_continue(state: ProductQueryState) -> str:
    """路由：最后一条消息带 tool_calls 则执行工具，否则结束。"""
    last = state["messages"][-1]
    return "tools" if getattr(last, "tool_calls", None) else "end"


async def summarize_node(state: ProductQueryState) -> dict:
    """消息过多时把旧消息摘要成一条 SystemMessage，防止上下文爆炸。"""
    messages = state["messages"]
    if len(messages) < settings.summarize_threshold:
        return {}

    old = messages[:-settings.keep_recent]
    recent = messages[-settings.keep_recent:]
    summary_prompt = (
        "请用 3 句话总结以下对话的关键信息（用户身份、查询过的产品、结论）：\n\n"
        + "\n".join(f"[{m.type}] {str(m.content)[:200]}" for m in old)
    )
    response = await raw_llm.ainvoke([HumanMessage(content=summary_prompt)])
    return {
        "messages": [SystemMessage(content=f"[历史摘要] {response.content}"), *recent]
    }


async def decompose_node(state: ProductQueryState) -> dict:
    """多步查询分解：拆分子查询、执行后把结果注入给 agent 综合。

    默认图中未启用该节点；如需启用，可在 :func:`build_graph` 中注册。
    """
    question = ""
    for message in reversed(state["messages"]):
        if isinstance(message, HumanMessage):
            question = message.content
            break
    if not question:
        return {}

    response = await raw_llm.ainvoke(
        [HumanMessage(content=DECOMPOSE_PROMPT.format(question=question))]
    )
    content = response.content.strip()
    if content.upper().startswith("NO") or "[" not in content:
        return {}

    try:
        match = re.search(r"\[.*?\]", content, re.DOTALL)
        sub_queries = json.loads(match.group()) if match else []
    except (ValueError, AttributeError):
        sub_queries = []
    if not sub_queries:
        return {}

    logger.info("[DECOMPOSE] 识别到 %s 个子查询：%s", len(sub_queries), sub_queries)
    results = []
    for query in sub_queries[:5]:
        try:
            results.append({
                "query": query,
                "result": json.loads(await run_flexible_query(query, get_current_user())),
            })
        except Exception as exc:  # noqa: BLE001 - 子查询异常转为结果项
            results.append({"query": query, "error": str(exc)})

    return {"messages": [SystemMessage(content=(
        "[多步查询已完成] 以下是各子查询的执行结果，请基于这些数据综合回答用户问题：\n\n"
        + json.dumps(results, ensure_ascii=False, indent=2)
    ))]}


def build_graph():
    """构建并编译 Agent 图。"""
    workflow = StateGraph(ProductQueryState)
    workflow.add_node("summarize", summarize_node)
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", tool_node)
    workflow.add_edge(START, "summarize")
    workflow.add_edge("summarize", "agent")
    workflow.add_conditional_edges("agent", should_continue, {"tools": "tools", "end": END})
    workflow.add_edge("tools", "agent")
    return workflow.compile(checkpointer=build_checkpointer())


graph = build_graph()
