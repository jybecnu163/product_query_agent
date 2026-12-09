"""自然语言转只读 SQL 与执行。

安全边界分三层：
1. Prompt 约束 LLM 只生成单条 SELECT；
2. `validate_readonly_sql()` 用 sqlglot 解析 AST 并拒绝写操作/危险导出；
3. `apply_permission_filter()` 在服务端按用户前缀注入过滤条件。

生产环境仍必须使用只读数据库账号作为最后一道防线。
"""
import json
import re

import sqlglot
from langchain_core.messages import HumanMessage
from sqlglot import exp

from ..core.constants import CATEGORY_MAP
from ..core.logging import logger
from ..core.security import UserContext, get_current_user
from ..infra.llm import raw_llm
from ..repositories.product import execute_readonly_sql

PRODUCT_SCHEMA = """表 product(id BIGINT, name VARCHAR, stock INT, price DECIMAL,
            start_time DATETIME, end_time DATETIME, version INT)"""

NL2SQL_PROMPT = """你是 MySQL 专家。根据用户问题生成一条只读 SQL。

表结构：{schema}
{category_hint}{permission_hint}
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
    r"\b(UPDATE|DELETE|DROP|INSERT|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|CALL|EXEC|SLEEP|BENCHMARK|LOAD_FILE)\b",
    re.IGNORECASE,
)

FORBIDDEN_NODE_TYPES = {
    "Insert", "Update", "Delete", "Drop", "Create", "Alter",
    "TruncateTable", "Command", "Grant", "Revoke", "Merge",
}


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
    """用 AST 校验 SQL 是否为安全的单条只读语句；返回错误原因或 None。"""
    if not sql_text:
        return "SQL 为空"
    if ";" in sql_text:
        return "只允许单条 SQL 语句"
    if DANGEROUS_SQL_PATTERN.search(sql_text):
        return "检测到危险 SQL，已拒绝执行"

    try:
        statements = sqlglot.parse(sql_text, read="mysql")
    except sqlglot.errors.ParseError as exc:
        return f"SQL 解析失败：{exc}"
    if len(statements) != 1 or statements[0] is None:
        return "只允许单条 SQL 语句"

    tree = statements[0]
    if not isinstance(tree, exp.Select):
        return "只允许 SELECT 查询"
    if tree.args.get("into"):
        return "禁止 SELECT ... INTO 导出"

    for node in tree.walk():
        if node.__class__.__name__ in FORBIDDEN_NODE_TYPES:
            return "检测到写操作，已拒绝执行"

    normalized = re.sub(r"\s+", "", sql_text).lower()
    has_time = (
        "start_time" in normalized
        and "end_time" in normalized
        and ("now()" in normalized or "current_timestamp" in normalized)
    )
    if not has_time:
        return "SQL 必须包含 NOW() BETWEEN start_time AND end_time 有效期条件"
    return None


def apply_permission_filter(sql_text: str, user: UserContext) -> str:
    """在服务端按用户前缀注入 name 过滤条件，防止 flexible_query 越权。"""
    try:
        tree = sqlglot.parse_one(sql_text, read="mysql")
    except sqlglot.errors.ParseError:
        return sql_text  # 后续统一校验会拒绝非法 SQL

    if user.role == "admin":
        return tree.sql(dialect="mysql")

    if not user.allowed_prefixes:
        deny_all = exp.EQ(this=exp.Literal.number(1), expression=exp.Literal.number(0))
        return tree.where(deny_all, append=True).sql(dialect="mysql")

    condition = exp.Paren(
        this=exp.or_(*[
            exp.Like(
                this=exp.column("name"),
                expression=exp.Literal.string(f"{prefix}%"),
            )
            for prefix in user.allowed_prefixes
        ])
    )
    return tree.where(condition, append=True).sql(dialect="mysql")


def _permission_hint(user: UserContext) -> str:
    if user.role == "admin":
        return ""
    if not user.allowed_prefixes:
        return "【权限约束】当前用户无权访问任何产品，任何查询结果都不得返回产品数据。\n"
    prefixes = "、".join(f"'{p}%'" for p in user.allowed_prefixes)
    return f"【权限约束】结果必须额外满足 name LIKE 以下前缀之一：{prefixes}。\n"


async def generate_sql(question: str, user: UserContext | None = None) -> tuple[str, str | None]:
    """生成、修正、注入权限并校验 SQL，返回 (sql, error)。"""
    user = user or get_current_user()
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
        permission_hint=_permission_hint(user),
        question=question,
    )
    response = await raw_llm.ainvoke([HumanMessage(content=prompt)])
    sql_text = response.content.strip()
    sql_text = re.sub(r"^```(sql)?\s*", "", sql_text, flags=re.IGNORECASE)
    sql_text = re.sub(r"\s*```$", "", sql_text)
    sql_text = sql_text.strip().rstrip(";").strip()

    if name_filter:
        matched_prefixes = [p for values in CATEGORY_MAP.values() for p in values]
        has_target_prefix = any(p.lower() in sql_text.lower() for p in matched_prefixes)
        if not has_target_prefix:
            logger.warning("[flexible_query] LLM 生成的 SQL 未使用类别过滤，强制重写：%s", sql_text)
            replacement = name_filter if name_filter.startswith("(") else f"({name_filter})"
            sql_text = re.sub(
                r"name\s+LIKE\s+'%[^%]+%'", replacement, sql_text, flags=re.IGNORECASE
            )

    sql_text = apply_permission_filter(sql_text, user)
    return sql_text, validate_readonly_sql(sql_text)


async def run_flexible_query(question: str, user: UserContext | None = None) -> str:
    """自然语言查询的完整流程，返回 JSON 字符串。"""
    sql_text, error = await generate_sql(question, user)
    if error:
        return json.dumps({"error": error}, ensure_ascii=False)

    try:
        data = await execute_readonly_sql(sql_text)
    except Exception as exc:  # noqa: BLE001 - SQL 执行错误转为工具结果返回
        logger.exception("flexible_query 执行失败：%s", sql_text)
        return json.dumps({"error": str(exc), "sql": sql_text}, ensure_ascii=False)

    if not data:
        return json.dumps({
            "sql": sql_text, "data": [], "message": "SQL 执行成功但未匹配到记录。",
        }, ensure_ascii=False)
    return json.dumps({"sql": sql_text, "data": data}, ensure_ascii=False)
