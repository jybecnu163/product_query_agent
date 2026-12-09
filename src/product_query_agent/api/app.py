"""FastAPI 应用装配与生命周期。"""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..core.logging import logger
from ..infra.cache import close_cache
from ..infra.checkpointer import close_checkpointer, setup_checkpointer
from ..infra.database import dispose_engine
from ..infra.metrics import metrics
from ..infra.ratelimit import close_ratelimit
from ..infra.semantic import semantic_index
from ..services.tasks import semantic_rebuild_task, stock_monitor_task
from .middleware import RequestIdMiddleware
from .routers import admin, auth, chat, feedback, pages, products
from .schemas import ErrorResponse

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: object | None = None,
) -> JSONResponse:
    """构造统一的错误响应，携带当前请求 ID（如已设置）。"""
    payload = ErrorResponse(
        error={
            "code": code,
            "message": message,
            "request_id": getattr(request.state, "request_id", None),
            "details": details,
        }
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("应用启动")
    metrics.setup()
    await setup_checkpointer()

    background = [
        asyncio.create_task(stock_monitor_task()),
        asyncio.create_task(semantic_rebuild_task()),
    ]
    try:
        await semantic_index.rebuild()
        yield
    finally:
        for task in background:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        try:
            await close_cache()
        except Exception as exc:  # noqa: BLE001 - 资源清理失败不阻断后续释放
            logger.warning("关闭缓存失败：%s", exc)
        try:
            await close_checkpointer()
        except Exception as exc:  # noqa: BLE001 - 资源清理失败不阻断后续释放
            logger.warning("关闭 Checkpointer 失败：%s", exc)
        try:
            await close_ratelimit()
        except Exception as exc:  # noqa: BLE001 - 资源清理失败不阻断后续释放
            logger.warning("关闭限流客户端失败：%s", exc)
        await dispose_engine()
        logger.info("资源已清理")


def create_app() -> FastAPI:
    """应用工厂，便于测试时创建独立实例。"""
    app = FastAPI(
        title="Product Query Agent",
        version=__version__,
        description="基于 FastAPI + LangGraph 的产品只读查询助手",
        lifespan=lifespan,
    )
    app.add_middleware(RequestIdMiddleware)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        return _error_response(
            request, exc.status_code,
            "http_error", str(exc.detail), exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            request, 422, "validation_error", "请求参数校验失败", jsonable_encoder(exc.errors())
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理异常")
        return _error_response(request, 500, "internal_error", "服务器内部错误")

    for module in (pages, auth, chat, products, feedback, admin):
        app.include_router(module.router)
    return app


app = create_app()
