"""页面路由。"""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..templating import templates

router = APIRouter()


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
@router.get("/test", response_class=HTMLResponse, include_in_schema=False)
async def test_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "test.html")


@router.get("/admin", response_class=HTMLResponse, include_in_schema=False)
async def admin_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "admin.html")
