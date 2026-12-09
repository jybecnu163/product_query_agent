"""LLM 实例（裸模型，不绑定工具）。

工具绑定发生在 Agent 图层，避免 tools 与 llm 循环依赖。
"""
from langchain_ollama import ChatOllama

from ..core.config import settings

raw_llm = ChatOllama(
    model=settings.ollama_model,
    base_url=f"http://{settings.ollama_host}:{settings.ollama_port}",
    temperature=0,
)
