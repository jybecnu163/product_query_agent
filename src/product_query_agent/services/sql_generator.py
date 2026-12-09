"""自然语言转只读 SQL 与执行。

LLM 负责生成 SQL，安全边界由本模块统一校验：
只允许单条 SELECT，禁止任何写操作关键字。
生产环境仍强烈建议使用只读数据库账号。
"""
import json
import re

from langchain_core.messages import HumanMessage

from ..core.constants import CATEGORY_MAP
from ..core.logging import logger
from ..infra.llm import raw_llm
from ..repositories.product import execute_readonly_sql

PRODUCT_SCHEMA = """表 product(id BIGINT, name VARCHAR, stock INT, price DECIMAL,
            start_time DATETIME, end_time DATETIME, version INT)"""

NL2SQL_PROMPT = """你是 MySQL 专家。根据用户问题生成一条只读 SQL。

表结构：{schema}
{category_hint}
严格规则：
- 只允许 SELECT
- 必须加 WHERE start_time <= NOW() AND end_time >= NOW()
- 只返回 SQL 语句，不要解释

示例：
Q: 价格最高的 2 个手机
A: SELECT name, price, stock FROM product WHERE name LIKE '%iPhone%' AND NOW() BETWEEN start_time AND end_time ORDER BY price DESC LIMIT 2

Q: 最贵2个手机的平均库存
A: SELECT AVG(stock) AS avg_stock, COUNT(*) AS cnt FROM (SELECT stock FROM product WHERE name LIKE '%iPhone%' AND NOW() BETWEEN start_time AND end_time ORDER BY price DESC LIMIT 2) t

Q: 库存超过 20 的产品有哪些
A: SELECT name, stock FROM product WHERE stock > 20 AND NOW() BETWEEN start_time AND end_time

Q: 所有产品的平均价格
A: SELECT AVG(price) AS avg_price FROM product WHERE NOW() BETWEEN start_time AND end_time

用户问题：{question}
SQL:"""

DANGEROUS_SQL_PATTERN = re.compile(
    r"\b(UPDATE|DELETE|DROP|INSERT|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|CALL|EXEC)\b",
    re.IGNORECASE,
)


def build_name_filter(question: str) -> str | None:
    """从问题中识别类别词，返回 SQL name 过滤条件。"""
    q_lower = question.lower()
    matched_patterns = []
    for keyword, prefixes in CATEGORY_MAP.items():
        if keyword.lower() in q_lower:
            or_parts = [f"name LIKE '%{p}%'" for p in prefixes]
            matched_patterns.append("(" + " OR ".join(or_parts) + ")")
    return " OR ".join(matched_patterns) if matched_patterns else None


def validate_readonly_sql(sql_text: str) -> str | None:
    """校验 SQL 是否为安全的单条只读语句；返回错误原因或 None。"""
    if not sql_text:
        return "SQL 为空"
    if ";" in sql_text:
        return "只允许单条 SQL 语句"
    if DANGEROUS_SQL_PATTERN.search(sql_text):
        return "检测到危险 SQL，已拒绝执行"
    if not sql_text.upper().startswith("SELECT"):
        return "只允许 SELECT 查询"
    return None


async def generate_sql(question: str) -> tuple[str, str | None]:
    """生成并校验 SQL，返回 (sql, error)。"""
    name_filter = build_name_filter(question)
    category_hint = ""
    if name_filter:
        category_hint = (
            "【重要】已在问题中识别到类别词，SQL 必须使用以下过滤条件"
            f"（不要用其他 name 条件）：\n    {name_filter}\n"
        )
        logger.info("[flexible_query] 识别到类别过滤：%s", name_filter)

    prompt = NL2SQL_PROMPT.format(
        schema=PRODUCT_SCHEMA,
        category_hint=category_hint,
        question=question,
    )
    response = await raw_llm.ainvoke([HumanMessage(content=prompt)])
    sql_text = response.content.strip()
    sql_text = re.sub(r"^```(sql)?\s*", "", sql_text, flags=re.I)
    sql_text = re.sub(r"\s*```$", "", sql_text)
    sql_text = sql_text.strip().rstrip(";").strip()

    # 若 LLM 忽略了类别提示，强制修正错误的 name LIKE 条件。
    if name_filter:
        matched_prefixes = [p for values in CATEGORY_MAP.values() for p in values]
        has_target_prefix = any(p.lower() in sql_text.lower() for p in matched_prefixes)
        if not has_target_prefix:
            logger.warning("[flexible_query] LLM 生成的 SQL 未使用类别过滤，强制重写：%s", sql_text)
            replacement = name_filter if name_filter.startswith("(") else f"({name_filter})"
            sql_text = re.sub(
                r"name\s+LIKE\s+'%[^%]+%'", replacement, sql_text, flags=re.I
            )

    return sql_text, validate_readonly_sql(sql_text)


async def run_flexible_query(question: str) -> str:
    """自然语言查询的完整流程，返回 JSON 字符串。"""
    sql_text, error = await generate_sql(question)
    if error:
        return json.dumps({"error": error}, ensure_ascii=False)

    try:
        data = await execute_readonly_sql(sql_text)
    except Exception as exc:
        logger.exception("flexible_query 执行失败：%s", sql_text)
        return json.dumps({"error": str(exc), "sql": sql_text}, ensure_ascii=False)

    if not data:
        return json.dumps({
            "sql": sql_text, "data": [], "message": "SQL 执行成功但未匹配到记录。",
        }, ensure_ascii=False)
    return json.dumps({"sql": sql_text, "data": data}, ensure_ascii=False)
