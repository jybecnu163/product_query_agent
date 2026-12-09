"""语义搜索引擎：sentence-transformers + 向量索引持久化。"""
import asyncio
import json
import time
from pathlib import Path

import numpy as np
from sqlalchemy import text

from ..core.config import settings
from ..core.logging import logger
from .database import get_engine


class ProductSemanticIndex:
    """产品语义索引，惰性加载模型并支持磁盘缓存与增量更新。"""

    def __init__(self) -> None:
        self.model = None
        self.products: list[dict] = []
        self.vectors: np.ndarray | None = None
        self.last_rebuild: float = 0
        self.index_path = Path(settings.semantic_index_path)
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

    @staticmethod
    def _signature(products: list[dict]) -> str:
        """用产品关键字段生成索引签名，判断磁盘缓存是否仍有效。"""
        return json.dumps(
            [(p["id"], p["name"], p["stock"], p["price"]) for p in products],
            ensure_ascii=False,
        )

    def _load(self, products: list[dict]) -> bool:
        """加载磁盘索引；数据签名一致时直接复用，无需加载模型。"""
        if not self.index_path.exists():
            return False
        try:
            with np.load(self.index_path, allow_pickle=True) as data:
                meta = json.loads(str(data["meta"]))
                vectors = data["vectors"]
            if meta.get("signature") != self._signature(products):
                return False
            if vectors.shape[0] != len(products):
                return False
            self.products = products
            self.vectors = vectors
            self.last_rebuild = time.time()
            logger.info("语义索引从磁盘加载：%s 个产品", len(products))
            return True
        except Exception as exc:  # noqa: BLE001 - 缓存损坏时回退全量重建
            logger.warning("语义索引加载失败，将重建：%s", exc)
            return False

    def _save(self, products: list[dict]) -> None:
        """持久化向量与数据签名。"""
        try:
            self.index_path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(
                self.index_path,
                vectors=self.vectors,
                meta=json.dumps(
                    {"signature": self._signature(products)}, ensure_ascii=False
                ),
            )
        except Exception as exc:  # noqa: BLE001 - 缓存写入失败不影响查询
            logger.warning("语义索引持久化失败：%s", exc)

    async def rebuild(self, force: bool = False) -> None:
        """从数据库拉取有效产品；数据未变化时复用磁盘索引，否则全量重建。"""
        async with self._lock:
            try:
                async with get_engine().connect() as conn:
                    result = await conn.execute(text("""
                        SELECT id, name, stock, price FROM product
                        WHERE NOW() BETWEEN start_time AND end_time
                    """))
                    rows = result.fetchall()

                products = [
                    {
                        "id": r[0], "name": r[1], "stock": r[2], "price": float(r[3]),
                        "text": self._make_text(r[1], float(r[3]), r[2]),
                    }
                    for r in rows
                ]

                if not force and products and self._load(products):
                    return

                self._ensure_model()
                if products:
                    texts = [p["text"] for p in products]
                    self.vectors = self.model.encode(
                        texts, normalize_embeddings=True, show_progress_bar=False
                    )
                else:
                    self.vectors = np.array([])

                self.products = products
                self.last_rebuild = time.time()
                self._save(products)
                logger.info("语义索引重建完成：%s 个产品", len(products))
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
