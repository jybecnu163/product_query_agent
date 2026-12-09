"""管理看板统计查询。"""
import json

from sqlalchemy import text

from ..infra.database import get_engine


async def get_admin_stats(days: int = 7) -> dict:
    """汇总最近 N 天的查询、工具使用与反馈情况。"""
    async with get_engine().connect() as conn:
        trend = await conn.execute(text("""
            SELECT DATE(created_at) AS d,
                   COUNT(*) AS total,
                   SUM(CASE WHEN status='ok' THEN 1 ELSE 0 END) AS ok_cnt,
                   SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS err_cnt,
                   ROUND(AVG(duration_ms)) AS avg_ms
            FROM query_log
            WHERE created_at >= DATE_SUB(NOW(), INTERVAL :days DAY)
            GROUP BY DATE(created_at)
            ORDER BY d
        """), {"days": days})
        trend_rows = [dict(r._mapping) for r in trend.fetchall()]

        top_q = await conn.execute(text("""
            SELECT question, COUNT(*) AS cnt
            FROM query_log
            WHERE created_at >= DATE_SUB(NOW(), INTERVAL :days DAY)
            GROUP BY question
            ORDER BY cnt DESC
            LIMIT 10
        """), {"days": days})
        top_questions = [dict(r._mapping) for r in top_q.fetchall()]

        tools_usage = await conn.execute(text("""
            SELECT tools_used FROM query_log
            WHERE created_at >= DATE_SUB(NOW(), INTERVAL :days DAY)
        """), {"days": days})
        tool_counter: dict = {}
        for row in tools_usage.fetchall():
            try:
                for name in json.loads(row[0] or "[]"):
                    tool_counter[name] = tool_counter.get(name, 0) + 1
            except (ValueError, TypeError):
                pass

        fb = await conn.execute(text("""
            SELECT
                SUM(CASE WHEN rating=1 THEN 1 ELSE 0 END) AS good,
                SUM(CASE WHEN rating=-1 THEN 1 ELSE 0 END) AS bad,
                COUNT(*) AS total
            FROM feedback
            WHERE created_at >= DATE_SUB(NOW(), INTERVAL :days DAY)
        """), {"days": days})
        fb_row = fb.fetchone()

        bad_cases = await conn.execute(text("""
            SELECT question, answer, comment, prompt_version, created_at
            FROM feedback
            WHERE rating = -1
              AND created_at >= DATE_SUB(NOW(), INTERVAL :days DAY)
            ORDER BY created_at DESC
            LIMIT 20
        """), {"days": days})
        bad_list = [dict(r._mapping) for r in bad_cases.fetchall()]

    good = fb_row[0] or 0
    bad = fb_row[1] or 0
    total = fb_row[2] or 0
    return {
        "days": days,
        "trend": trend_rows,
        "top_questions": top_questions,
        "tools_usage": tool_counter,
        "feedback": {
            "good": good,
            "bad": bad,
            "total": total,
            "good_rate": f"{(good / total * 100):.1f}%" if total else "N/A",
        },
        "bad_cases": bad_list,
    }
