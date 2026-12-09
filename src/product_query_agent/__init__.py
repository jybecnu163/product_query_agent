"""Product Query Agent — 基于 FastAPI + LangGraph 的产品查询助手。"""
import os

from .core.config import settings

# 在任何子模块导入前设置 HuggingFace 镜像 / 离线模式
os.environ.setdefault("HF_ENDPOINT", settings.hf_endpoint)
if settings.hf_offline:
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

__version__ = "1.0.0"
