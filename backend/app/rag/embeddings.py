"""
BGE Embedding 模型封装
- 本地 BGE-large-zh-v1.5 模型封装为 LangChain Embeddings 兼容接口
- GPU 推理，float16 精度，1024 维向量
- 全局单例，供知识库向量化与检索查询复用
"""

from typing import List

import torch
from sentence_transformers import SentenceTransformer

from app.core.config import settings

DEFAULT_MODEL_PATH = settings.EMBEDDING_MODEL_PATH   # 从 .env 读取，避免硬编码

def _auto_device() -> str:
    """自动探测推理设备：有 CUDA 用 GPU，否则退回 CPU。"""
    return "cuda" if torch.cuda.is_available() else "cpu"

class BGEEmbeddings:
    """BGE-large-zh-v1.5 的封装，兼容 LangChain Embeddings 接口。
    类比：把模型包成「标准插头」，下游向量库只认这个插头规格。"""

    def __init__(self, model_path: str = DEFAULT_MODEL_PATH, device: str = None):
        if not model_path:
            raise ValueError("EMBEDDING_MODEL_PATH 未配置，请在 .env 中设置 BGE 向量模型本地路径")
        device = device or _auto_device()
        self.model = SentenceTransformer(model_path, device=device)
        self.model.max_seq_length = 512          # 截断长度，覆盖所有 chunk
        if device == "cuda":
            self.model = self.model.half()       # GPU 上转 float16，显存减半

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """批量向量化（用于知识库文档）。返回 1024 维向量列表。"""
        if isinstance(texts, str):               # 容错：单条字符串转列表
            texts = [texts]
        vectors = self.model.encode(
            texts,
            batch_size=32,                       # GPU 批量，吞吐优先
            normalize_embeddings=True,           # L2 归一化，配合 COSINE 度量
            show_progress_bar=False,
        )
        return vectors.tolist()

    def embed_query(self, text: str) -> List[float]:
        """单条查询向量化（用于用户提问）。"""
        return self.embed_documents([text])[0]