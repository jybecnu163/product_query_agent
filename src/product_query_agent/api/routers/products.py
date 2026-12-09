"""产品列表路由。"""
import json

from fastapi import APIRouter

from ...core.security import UserContext, current_user
from ...services.product_tools import query_active_product

router = APIRouter()


@router.get("/products")
async def list_products() -> dict:
    """返回全部有效产品（图表数据源）。"""
    token = current_user.set(UserContext(user_id="chart", role="admin"))
    try:
        return json.loads(await query_active_product.ainvoke({"name": ""}))
    finally:
        current_user.reset(token)
