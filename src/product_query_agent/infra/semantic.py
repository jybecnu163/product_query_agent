"""语义搜索引擎：sentence-transformers + 向量检索。"""
import asyncio
import time

import numpy as np
from sqlalchemy import text

from ..core.config import settings
from ..core.logging import logger
from .database import get_engine


class ProductSemanticIndex:
    """产品语义索引，惰性加载模型并定时从数据库重建。"""

    def __init__(self) -> None:
        self.model = None
        self.products: list[dict] = []
        self.vectors: np.ndarray | None = None
        self.last_rebuild: float = 0
        self._lock = asyncio.Lock()

    def _ensure_model(self) -> None:
        if self.model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("加载语义模型：%s", settings.semantic_model)
            self.model = SentenceTransformer(settings.semantic_model)

    @staticmethod
    def _make_text(name: str, price: float, stock: int) -> str:
        """把结构化字段转成自然语言描述，便于匹配"便宜的手机"这类查询。"""
        if price < 300:
            level = "便宜 低价 经济实惠 入门级"
        elif price < 800:
            level = "适中 中档 性价比高"
        else:
            level = "高端 昂贵 旗舰级"
        stock_desc = "现货充足" if stock > 20 else ("库存一般" if stock > 5 else "库存紧张")
        return f"{name} {level} 价格{price}元 {stock_desc} 库存{stock}件"

    async def rebuild(self) -> None:
        """从数据库拉取全部有效产品，重新生成向量索引。"""
        async with self._lock:
            try:
                self._ensure_model()
                async with get_engine().connect() as conn:
                    result = await conn.execute(text("""
                        SELECT id, name, stock, price FROM product
                        WHERE NOW() BETWEEN start_time AND end_time
                    """))
                    rows = result.fetchall()

                self.products = [
                    {
                        "id": r[0], "name": r[1], "stock": r[2], "price": float(r[3]),
                        "text": self._make_text(r[1], float(r[3]), r[2]),
                    }
                    for r in rows
                ]
                if self.products:
                    texts = [p["text"] for p in self.products]
                    self.vectors = self.model.encode(
                        texts, normalize_embeddings=True, show_progress_bar=False
                    )
                else:
                    self.vectors = np.array([])

                self.last_rebuild = time.time()
                logger.info("语义索引重建完成：%s 个产品", len(self.products))
            except Exception as exc:  # noqa: BLE001 - 索引重建失败保留旧索引
                logger.exception("语义索引重建失败：%s", exc)

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """语义搜索，返回相似度最高的 top_k 个产品。"""
        if self.vectors is None or len(self.products) == 0:
            return []
        self._ensure_model()

        q_vec = self.model.encode([query], normalize_embeddings=True, show_progress_bar=False)
        scores = (self.vectors @ q_vec.T).flatten()
        top_idx = scores.argsort()[::-1][:top_k]

        results = []
        for i in top_idx:
            if scores[i] < settings.semantic_min_score:
                continue
            results.append({**self.products[i], "score": float(scores[i])})
        return results


semantic_index = ProductSemanticIndex()


async def semantic_rebuild_task() -> None:
    """后台任务：定期重建语义索引。"""
    while True:
        await asyncio.sleep(settings.semantic_rebuild_interval)
        try:
            await semantic_index.rebuild()
        except Exception as exc:  # noqa: BLE001 - 后台任务需持续运行
            logger.exception("语义重建任务异常：%s", exc)
