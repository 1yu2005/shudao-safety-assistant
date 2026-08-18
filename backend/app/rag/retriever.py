"""
混合检索 + RRF 融合 + Reranker 精排
- 双路召回：向量（语义）+ BM25（关键词）
- RRF（Reciprocal Rank Fusion）融合算法
- BGE Reranker 深度重排
- 阈值过滤：score >= 0.3
"""

from typing import Dict, List

import jieba
from loguru import logger
from rank_bm25 import BM25Okapi

from app.rag import get_embedding_model, get_reranker_model
from app.rag.vector_store import vector_store

RRF_K = 60        # RRF 平滑常数
SCORE_THRESHOLD = 0.3


class HybridRetriever:
    """双路召回 + RRF 融合 + Reranker 精排。
    类比：先广撒网（向量）再精准点射（关键词），最后由专家（Reranker）拍板。"""

    def __init__(self, chunks: List[dict] = None):
        # BM25 基于内存 chunk 构建，与向量库共用 chunk_id 关联
        self.chunks = chunks or []
        self.bm25 = None
        if self.chunks:
            self._build_bm25()

    def _build_bm25(self):
        """用 jieba 分词后的 chunk 构建 BM25 索引。"""
        tokenized = [list(jieba.cut(c["text"])) for c in self.chunks]
        self.bm25 = BM25Okapi(tokenized)

    # ---------- 双路召回 ----------
    def _vector_search(self, query: str, top_k: int = 20) -> List[dict]:
        q_emb = get_embedding_model().embed_query(query)
        return vector_store.search(q_emb, top_k=top_k)

    def _bm25_search(self, query: str, top_k: int = 5) -> List[dict]:
        if self.bm25 is None:
            return []
        q_tokens = list(jieba.cut(query))
        scores = self.bm25.get_scores(q_tokens)
        # 取分数最高的 top_k 个 chunk 索引
        top_idx = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]
        return [{"chunk_id": self.chunks[i]["chunk_id"], "content": self.chunks[i]["text"],
                 "metadata": self.chunks[i]["metadata"]} for i in top_idx]

    # ---------- RRF 融合 ----------
    def _rrf(self, *result_lists: List[dict], k: int = RRF_K) -> List[dict]:
        """多路结果按 RRF 融合：score = Σ 1/(k + rank)。
        两条路都召回的文档会得到更高融合分，实现「交叉印证」。"""
        fused: Dict[str, dict] = {}
        for results in result_lists:
            for rank, doc in enumerate(results):
                cid = doc["chunk_id"]
                if cid not in fused:
                    fused[cid] = {**doc, "_rrf": 0.0}
                fused[cid]["_rrf"] += 1.0 / (k + rank + 1)
        ranked = sorted(fused.values(), key=lambda d: d["_rrf"], reverse=True)
        return ranked

    # ---------- 对外主接口 ----------
    def retrieve(self, query: str, top_k: int = 5) -> List[dict]:
        """完整流水线：召回 -> 融合 -> 精排 -> 阈值过滤。

        向量检索（Milvus）失败时自动降级为仅 BM25 检索，不阻塞主流程
        （RAG 为可选增强，向量库不可用不应导致业务接口 500）。
        """
        vector_hits = []
        try:
            vector_hits = self._vector_search(query, top_k=20)
        except Exception as e:
            logger.warning("向量检索失败（Milvus 不可用），降级为仅 BM25 检索: {}", e)

        bm25_hits = self._bm25_search(query, top_k=5)

        fused = self._rrf(vector_hits, bm25_hits, k=RRF_K)[:10]

        if not fused:
            return []

        reranked = get_reranker_model().rerank(query, fused, top_k=top_k)

        # 阈值过滤：Reranker 分数低于 0.3 的片段视为噪声
        return [d for d in reranked if d.get("score", 0) >= SCORE_THRESHOLD]

    # ---------- 阶段化检索（评估专用） ----------
    def retrieve_stages(self, query: str) -> dict:
        """返回检索流水线各阶段中间结果，供离线评估逐阶段计算指标。

        不改变线上 retrieve() 行为，仅额外暴露中间产物：
        - vector: 向量召回 top20（含相似度 score）
        - bm25:  BM25 召回 top5
        - rrf:   双路融合 top10（含融合分 _rrf）
        - rerank: BGE Reranker 精排 top5（含精排 score）
        - final:  阈值过滤后的最终结果（与 retrieve 一致）

        注意：本方法会触发 embedding 与 reranker 同时加载，
        内存受限的评估场景请使用各阶段子方法（_recall_stages / _rerank_stage）分步执行。
        """
        return {
            "vector": self._recall_stages(query)["vector"],
            "bm25": self._recall_stages(query)["bm25"],
            "rrf": self._recall_stages(query)["rrf"],
            "rerank": self._rerank_stage(query),
            "final": self.retrieve(query, top_k=5),
        }

    def _recall_stages(self, query: str) -> dict:
        """召回阶段（仅向量 + BM25 + RRF，不加载 Reranker）。"""
        vector_hits = []
        try:
            vector_hits = self._vector_search(query, top_k=20)
        except Exception as e:
            logger.warning("向量检索失败（Milvus 不可用）: {}", e)
        bm25_hits = self._bm25_search(query, top_k=5)
        fused = self._rrf(vector_hits, bm25_hits, k=RRF_K)[:10]
        return {"vector": vector_hits, "bm25": bm25_hits, "rrf": fused}

    def _rerank_stage(self, query: str, fused: List[dict] = None,
                      top_k: int = 5) -> List[dict]:
        """精排阶段：对 RRF 融合结果做 Reranker 重排（默认取 RRF top10）。"""
        if fused is None:
            fused = self._recall_stages(query)["rrf"]
        if not fused:
            return []
        return get_reranker_model().rerank(query, fused, top_k=top_k)


# 模块级单例（chunks 由启动流程注入，见 4.12 联调）
retriever = HybridRetriever()