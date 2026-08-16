"""
Milvus Lite 向量库封装（pymilvus MilvusClient 接口）
- 嵌入式本地文件持久化，无需启动 Milvus server
- 提供集合初始化、文档写入、向量检索与重建能力
- 支持 IVF_FLAT 索引 + COSINE 度量
"""

import os
from typing import List

from pymilvus import CollectionSchema, DataType, FieldSchema, MilvusClient
from pymilvus.milvus_client.index import IndexParams

# 使用绝对路径，避免不同工作目录导致指向不同数据库文件
MILVUS_URI = os.path.join(os.path.dirname(__file__), "..", "..", "milvus_data.db")
COLLECTION_NAME = "shudao_safety_kb"  # 知识库唯一集合
EMB_DIM = 1024                        # BGE 向量维度


class VectorStore:
    """Milvus Lite 封装：初始化 / 写入 / 检索 / 重建。
    类比：向量库是「带指纹的档案柜」，按语义相似度取档。

    连接为惰性初始化：MilvusClient 在首次访问 client 时才建立，
    避免模块 import 即产生连接副作用（测试收集、启动探测无 Milvus 时不失败）。
    """

    def __init__(self, uri: str = MILVUS_URI):
        self._uri = uri
        self._client = None

    @property
    def client(self):
        """首次访问时建立连接并确保集合存在（幂等）。"""
        if self._client is None:
            self._client = MilvusClient(uri=self._uri)
            self._ensure_collection_exists()
        return self._client

    def _ensure_collection_exists(self) -> None:
        """集合已存在则直接复用，否则创建（幂等挂载）。"""
        if not self.client.has_collection(COLLECTION_NAME):
            self._create_collection()

    def _create_collection(self) -> None:
        """新建集合并创建 IVF_FLAT 索引。"""
        schema = CollectionSchema(
            [
                # 主键 auto_id：由 Milvus 自动分配，写入时无需传 id
                FieldSchema("id", DataType.INT64, is_primary=True, auto_id=True),
                FieldSchema("chunk_id", DataType.VARCHAR, max_length=64),  # 稳定关联键
                FieldSchema("embedding", DataType.FLOAT_VECTOR, dim=EMB_DIM),  # BGE 向量
                FieldSchema("text", DataType.VARCHAR, max_length=8192),  # chunk 正文
                FieldSchema("metadata", DataType.JSON),  # source/article 等溯源信息
            ],
            description="蜀道安全助手知识库",
        )
        index_params = IndexParams()
        index_params.add_index(
            field_name="embedding",
            index_type="IVF_FLAT",
            metric_type="COSINE",
            params={"nlist": 128},
        )
        self.client.create_collection(
            collection_name=COLLECTION_NAME,
            schema=schema,
            index_params=index_params,
        )

    def add_documents(self, chunk_ids: List[str], texts: List[str],
                      embeddings: List[List[float]], metas: List[dict]) -> None:
        """批量写入：按字段名对齐（id 为 auto_id，无需传）。"""
        data = [
            {
                "chunk_id": chunk_id,
                "text": text,
                "embedding": emb,
                "metadata": meta,
            }
            for chunk_id, text, emb, meta in zip(chunk_ids, texts, embeddings, metas)
        ]
        self.client.insert(collection_name=COLLECTION_NAME, data=data)

    def search(self, query_embedding: List[float], top_k: int = 20) -> List[dict]:
        """按向量相似度检索 top_k 条，返回含 chunk_id/content/metadata/score 的列表。"""
        self.client.load_collection(collection_name=COLLECTION_NAME)
        res = self.client.search(
            collection_name=COLLECTION_NAME,
            data=[query_embedding],
            anns_field="embedding",
            search_params={"metric_type": "COSINE", "params": {"nprobe": 16}},
            limit=top_k,
            output_fields=["chunk_id", "text", "metadata"],
        )
        hits = []
        for hit in res[0]:  # 单查询，取第一组结果
            hits.append({
                "chunk_id": hit["entity"]["chunk_id"],
                "content": hit["entity"]["text"],
                "metadata": hit["entity"]["metadata"],
                "score": hit["distance"],  # COSINE 度量下即相似度
            })
        return hits

    def count(self) -> int:
        """返回集合内实体数量，供启动期判断索引是否已建。"""
        return self.client.get_collection_stats(
            collection_name=COLLECTION_NAME
        )["row_count"]

    def rebuild(self) -> None:
        """一键重建：删旧集合 -> 重建空集合（数据由 loader 重新写入）。"""
        if self.client.has_collection(COLLECTION_NAME):
            self.client.drop_collection(COLLECTION_NAME)
        self._ensure_collection_exists()


vector_store = VectorStore()  # 模块级单例，供 loader / retriever 共用
