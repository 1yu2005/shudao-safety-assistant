"""
Milvus Lite 向量库封装
- pymilvus 嵌入式模式，本地文件持久化
- 提供集合初始化、文档写入、向量检索与重建能力
- 支持 IVF_FLAT 索引 + COSINE 度量
"""

from typing import List, Optional
from pymilvus import MilvusClient, DataType

MILVUS_URI = "./milvus_data.db"       # 本地持久化文件（嵌入式）
COLLECTION_NAME = "shudao_safety_kb"
EMB_DIM = 1024

class VectorStore:
    """Milvus Lite 封装：初始化 / 写入 / 检索 / 重建。
    类比：向量库是「带指纹的档案柜」，按语义相似度取档。"""

    def __init__(self, uri: str = MILVUS_URI):
        self.client = MilvusClient(uri=uri)
        self._ensure_collection_exists()

    def _ensure_collection_exists(self):
        """确保集合存在，不存在则创建。"""
        if not self.client.has_collection(COLLECTION_NAME):
            self._create_collection()

    def _create_collection(self):
        """新建集合并创建 IVF_FLAT 索引。"""
        fields = [
            {"name": "id", "type": DataType.INT64, "auto_id": True},
            {"name": "chunk_id", "type": DataType.VARCHAR, "max_length": 64},
            {"name": "embedding", "type": DataType.FLOAT_VECTOR, "dim": EMB_DIM},
            {"name": "text", "type": DataType.VARCHAR, "max_length": 8192},
            {"name": "metadata", "type": DataType.JSON, "nullable": False},
        ]
        self.client.create_collection(
            collection_name=COLLECTION_NAME,
            schema=fields,
            description="蜀道安全助手知识库"
        )
        index_params = {
            "index_type": "IVF_FLAT",
            "metric_type": "COSINE",
            "params": {"nlist": 128},
        }
        self.client.create_index(
            collection_name=COLLECTION_NAME,
            field_name="embedding",
            index_params=index_params
        )

    def add_documents(self, chunk_ids: List[str], texts: List[str],
                      embeddings: List[List[float]], metas: List[dict]) -> None:
        """批量写入：按字段名对齐。"""
        data = []
        for chunk_id, text, emb, meta in zip(chunk_ids, texts, embeddings, metas):
            data.append({
                "chunk_id": chunk_id,
                "text": text,
                "embedding": emb,
                "metadata": meta,
            })
        self.client.insert(collection_name=COLLECTION_NAME, data=data)

    def search(self, query_embedding: List[float], top_k: int = 20) -> List[dict]:
        """按向量相似度检索 top_k 条，返回带 chunk_id/text/metadata 的列表。"""
        self.client.load_collection(collection_name=COLLECTION_NAME)
        res = self.client.search(
            collection_name=COLLECTION_NAME,
            data=[query_embedding],
            anns_field="embedding",
            search_params={"metric_type": "COSINE", "params": {"nprobe": 16}},
            limit=top_k,
            output_fields=["chunk_id", "text", "metadata"],
        )
        # 解析：Milvus 返回列表，取第一个查询结果
        hits = []
        for hit in res[0]:
            hits.append({
                "chunk_id": hit["entity"]["chunk_id"],
                "content": hit["entity"]["text"],
                "metadata": hit["entity"]["metadata"],
                "score": hit["distance"],      # COSINE 度量下即相似度
            })
        return hits

    def count(self) -> int:
        """返回集合内实体数量，供启动期判断索引是否已建。"""
        return self.client.get_collection_stats(collection_name=COLLECTION_NAME)["row_count"]

    def rebuild(self) -> None:
        """一键重建：删旧集合 -> 重建空集合（数据由 loader 重新写入）。"""
        if self.client.has_collection(COLLECTION_NAME):
            self.client.drop_collection(COLLECTION_NAME)
        self._ensure_collection_exists()

vector_store = VectorStore()   # 模块级单例，供 loader / retriever 共用