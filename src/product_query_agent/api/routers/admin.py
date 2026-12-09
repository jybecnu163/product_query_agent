"""管理 / 运维路由。"""
import logging

from fastapi import APIRouter, Depends, HTTPException

from ...infra.metrics import metrics
from ...infra.semantic import semantic_index
from ...repositories.prompt import list_prompts
from ...repositories.stats import get_admin_stats
from ..deps import require_admin
from ..schemas import RebuildResponse

logger = logging.getLogger("product_agent.api")
router = APIRouter(dependencies=[Depends(require_admin)])


@router.get("/metrics")
async def metrics_snapshot() -> dict:
    return metrics.snapshot()


@router.get("/admin/stats")
async def admin_stats(days: int = 7) -> dict:
    try:
        return await get_admin_stats(days)
    except Exception as exc:
        logger.exception("统计接口异常：%s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/prompts")
async def prompts() -> dict:
    try:
        return {"prompts": await list_prompts()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/admin/semantic/rebuild", response_model=RebuildResponse)
async def rebuild_semantic() -> RebuildResponse:
    await semantic_index.rebuild()
    return RebuildResponse(success=True, count=len(semantic_index.products))
