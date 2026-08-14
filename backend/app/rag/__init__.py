"""rag 包：RAG 检索引擎。

负责知识库向量化、检索与重排（BGE 模型），Day 4 起填充。
"""

embedding_model = None    # 全局 Embedding 单例
reranker_model = None     # 全局 Reranker 单例

def get_embedding_model():
    """惰性获取全局 Embedding 单例（未初始化则先加载）。
    类比：第一次进厨房才点火，之后一直复用这口锅。"""
    global embedding_model
    if embedding_model is None:
        from app.rag.embeddings import BGEEmbeddings
        embedding_model = BGEEmbeddings()
    return embedding_model

def get_reranker_model():
    """惰性获取全局 Reranker 单例。"""
    global reranker_model
    if reranker_model is None:
        from app.rag.reranker import BGEReranker
        reranker_model = BGEReranker()
    return reranker_model
