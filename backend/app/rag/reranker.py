"""
BGE Reranker 模型封装
- 本地 BGE-reranker-base 模型封装为 Cross-Encoder 精排接口
- GPU 批推理，对 Top-20 候选文档做深度语义交互精排
- 全局单例，供检索流水线使用
"""

from typing import Dict, List

from sentence_transformers import CrossEncoder

from app.core.config import settings
from app.rag.utils import auto_device

DEFAULT_RERANKER_PATH = settings.RERANKER_MODEL_PATH   # 从 .env 读取，避免硬编码

class BGEReranker:
    """BGE-reranker-base 的 Cross-Encoder 封装。
    类比：向量检索是「海选」，Reranker 是「评委逐一点评打分」。"""

    def __init__(self, model_path: str = DEFAULT_RERANKER_PATH,
                 device: str = None, batch_size: int = 8):
        if not model_path:
            raise ValueError("RERANKER_MODEL_PATH 未配置，请在 .env 中设置 BGE 重排模型本地路径")
        device = device or auto_device()
        self.model = CrossEncoder(model_path, device=device)
        self.batch_size = batch_size

    def rerank(self, query: str, docs: List[Dict], top_k: int = 5) -> List[Dict]:
        """对候选文档精排，返回按分数降序的前 top_k 条。
        入参 docs 每项需含 content 字段，其余字段原样透传。
        注意：返回新列表，不修改入参（避免调用方持有引用被意外篡改）。"""
        if not docs:
            return []

        # 1. 构造 (query, doc) 对列表，逐对做深度语义交互
        pairs = [(query, doc["content"]) for doc in docs]
        scores = self.model.predict(pairs, batch_size=self.batch_size)

        # 2. 浅拷贝文档并附加分数，用 sorted 返回新列表（不修改入参）
        scored = [{**doc, "score": float(score)} for doc, score in zip(docs, scores)]
        scored.sort(key=lambda d: d["score"], reverse=True)

        return scored[:top_k]