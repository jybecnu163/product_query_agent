"""LangChain 工具集（5 个）。

工具只负责编排业务流程：
数据访问委托 repositories，安全校验委托 sql_generator，缓存/指标委托 infra。
"""
import json
import time
from typing import List

from langchain_core.tools import tool

from ..core.config import settings
from ..core.logging import audit_logger, logger
from ..core.security import get_current_user
from ..infra.cache import get_cache, make_cache_key
from ..infra.metrics import metrics
from ..infra.semantic import semantic_index
from ..repositories.product import safe_fetch_active_products
from ..repositories.query_log import log_query
from .sql_generator import run_flexible_query


@tool
async def query_active_product(name: str) -> str:
    """查询当前有效的产品（含库存和价格），会校验用户权限。

    Args:
        name: 产品名称（模糊匹配）

    Returns:
        JSON 字符串，形如 {"found": true, "products": [...], "from_cache": false}
    """
    start_ts = time.monotonic()
    user = get_current_user()

    cache = await get_cache()
    cache_key = make_cache_key("active_product", user.user_id, name)
    cached = await cache.get(cache_key)
    if cached is not None:
        metrics.record_cache("hit")
        logger.info("[CACHE HIT] user=%s name=%r", user.user_id, name)
        result = json.loads(cached)
        result["from_cache"] = True
        return json.dumps(result, ensure_ascii=False)

    metrics.record_cache("miss")
    logger.info("[CACHE MISS] user=%s name=%r", user.user_id, name)

    rows, error = await safe_fetch_active_products(name)
    if error:
        metrics.record_query("error")
        return json.dumps({"found": False, "message": error}, ensure_ascii=False)

    accessible, denied = [], []
    for item in rows:
        if user.can_access(item["name"]):
            accessible.append(item)
        else:
            denied.append(item["name"])

    if denied:
        metrics.record_permission_denied()
        audit_logger.warning(
            "权限拦截 user=%s role=%s denied_count=%s denied_names=%s",
            user.user_id, user.role, len(denied), denied,
        )

    if not accessible:
        if denied:
            # 只返回数量，避免泄露具体有哪些产品存在
            return json.dumps({
                "found": False,
                "message": f"您没有权限访问匹配到的 {len(denied)} 个产品，请联系管理员。",
            }, ensure_ascii=False)
        return json.dumps({
            "found": False, "message": f"未找到名称包含 '{name}' 的有效产品",
        }, ensure_ascii=False)

    payload = {"found": True, "products": accessible}
    await cache.set(cache_key, json.dumps(payload, ensure_ascii=False), settings.cache_ttl)

    duration = time.monotonic() - start_ts
    metrics.record_query("ok", duration)
    audit_logger.info(
        "查询成功 user=%s name=%r results=%s duration_ms=%.2f",
        user.user_id, name, len(accessible), duration * 1000,
    )
    return json.dumps({**payload, "from_cache": False}, ensure_ascii=False)


@tool
async def query_products_batch(names: str) -> str:
    """批量查询多个产品，如 "iPhone 13,MacBook Pro,iPad"。

    Args:
        names: 逗号分隔的产品名称，最多 10 个
    """
    name_list = [n.strip() for n in names.split(",") if n.strip()][:10]
    results = {}
    for name in name_list:
        raw = await query_active_product.ainvoke({"name": name})
        results[name] = json.loads(raw)
    return json.dumps(results, ensure_ascii=False)


@tool
async def compare_products(names: List[str]) -> str:
    """对比多个产品的库存和价格，找出最便宜和库存最多的产品。

    Args:
        names: 产品名称列表，如 ["iPhone 13", "MacBook Pro"]
    """
    results = []
    for name in names[:5]:
        data = json.loads(await query_active_product.ainvoke({"name": name}))
        if data.get("found"):
            results.append({"query": name, "products": data["products"]})
        else:
            results.append({"query": name, "error": data.get("message")})

    all_products = [p for r in results if "products" in r for p in r["products"]]
    cheapest = min(all_products, key=lambda p: p["price"]) if all_products else None
    most_stock = max(all_products, key=lambda p: p["stock"]) if all_products else None

    return json.dumps({
        "comparisons": results,
        "summary": {
            "cheapest": cheapest["name"] if cheapest else None,
            "most_stock": most_stock["name"] if most_stock else None,
        },
    }, ensure_ascii=False)


@tool
async def flexible_query(question: str) -> str:
    """用自然语言灵活查询产品数据（支持排序、筛选、聚合、TOP N）。

    例如："价格最低的 3 个产品"、"库存超过 20 的产品"。
    """
    return await run_flexible_query(question, get_current_user())


@tool
async def semantic_search_products(query: str, top_k: int = 5) -> str:
    """语义搜索产品，适用于描述性 / 模糊查询，如"便宜的手机"。

    Args:
        query: 描述性查询语句
        top_k: 返回数量，默认 5
    """
    start_ts = time.monotonic()
    user = get_current_user()

    results = semantic_index.search(query, top_k=top_k)
    if not results:
        return json.dumps({
            "found": False, "message": f"未找到与 '{query}' 语义相关的产品",
        }, ensure_ascii=False)

    accessible, denied = [], []
    for item in results:
        if user.can_access(item["name"]):
            accessible.append({
                "id": item["id"], "name": item["name"],
                "stock": item["stock"], "price": item["price"],
                "similarity": round(item["score"], 3),
            })
        else:
            denied.append(item["name"])

    if denied:
        audit_logger.warning(
            "语义搜索权限拦截 user=%s denied_count=%s", user.user_id, len(denied)
        )

    await log_query(
        thread_id="-", user_id=user.user_id, question=query,
        tools=["semantic_search_products"],
        duration_ms=int((time.monotonic() - start_ts) * 1000),
        status="ok", from_cache=False,
    )

    if not accessible:
        return json.dumps({
            "found": False, "message": f"匹配到 {len(denied)} 个产品，但您无权查看",
        }, ensure_ascii=False)

    return json.dumps({
        "found": True, "products": accessible, "query": query,
    }, ensure_ascii=False)


tools = [
    query_active_product,
    query_products_batch,
    compare_products,
    flexible_query,
    semantic_search_products,
]
tools_by_name = {t.name: t for t in tools}
