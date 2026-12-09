"""查询日志与用户反馈数据访问。

写入失败只记录告警，绝不影响主流程。
"""
import json

from sqlalchemy import text

from ..core.logging import logger
from ..infra.database import get_engine


async def log_query(
    thread_id: str, user_id: str, question: str,
    tools: list[str], duration_ms: int,
    status: str, from_cache: bool,
    prompt_version: str | None = None,
) -> None:
    """记录一次查询，用于看板分析。"""
    try:
        async with get_engine().begin() as conn:
            await conn.execute(text("""
                INSERT INTO query_log
                    (thread_id, user_id, question, tools_used,
                     duration_ms, status, from_cache, prompt_version)
                VALUES
                    (:tid, :uid, :q, :tools,
                     :dur, :status, :fc, :pv)
            """), {
                "tid": thread_id, "uid": user_id,
                "q": question[:500], "tools": json.dumps(tools),
                "dur": duration_ms, "status": status,
                "fc": 1 if from_cache else 0, "pv": prompt_version,
            })
    except Exception as exc:  # noqa: BLE001 - 审计失败不影响主流程
        logger.warning("写入查询日志失败：%s（不影响主流程）", exc)


async def record_feedback(
    thread_id: str, user_id: str, question: str,
    answer: str, rating: int, comment: str | None = None,
    tool_calls: list[str] | None = None,
    prompt_version: str | None = None,
) -> bool:
    """记录用户反馈，返回是否成功。"""
    try:
        async with get_engine().begin() as conn:
            await conn.execute(text("""
                INSERT INTO feedback
                    (thread_id, user_id, question, answer,
                     rating, comment, tool_calls, prompt_version)
                VALUES
                    (:tid, :uid, :q, :a,
                     :r, :c, :tc, :pv)
            """), {
                "tid": thread_id, "uid": user_id,
                "q": question[:2000], "a": answer[:5000],
                "r": rating, "c": comment,
                "tc": json.dumps(tool_calls or []),
                "pv": prompt_version,
            })
        return True
    except Exception as exc:  # noqa: BLE001 - 审计失败不影响主流程
        logger.exception("记录反馈失败：%s", exc)
        return False
