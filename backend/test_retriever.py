"""临时脚本：测试 retriever 功能（输出到文件）"""
import sys
import os

os.chdir(os.path.dirname(os.path.abspath(__file__)))

f = open("_retriever_test_out.txt", "w", encoding="utf-8")

def log(msg):
    f.write(msg + "\n")
    f.flush()
    print(msg)

try:
    # 1. 从向量库反查 chunks（用于构建 BM25）
    from app.rag.vector_store import vector_store
    count = vector_store.count()
    log(f"OK: 向量库有 {count} 条数据")

    # 2. 加载 chunks（这里简化：只取前 10 条做测试）
    from app.rag.knowledge_loader import load_documents
    chunks = load_documents()[:10]  # 测试用，取前 10 条
    log(f"OK: 加载了 {len(chunks)} 条 chunks")

    # 3. 初始化 retriever
    from app.rag.retriever import HybridRetriever
    retriever = HybridRetriever(chunks)
    log("OK: BM25 索引构建完成")

    # 4. 测试检索
    query = "生产经营单位主要负责人职责"
    results = retriever.retrieve(query, top_k=3)
    log(f"OK: 检索命中 {len(results)} 条")

    for i, hit in enumerate(results, 1):
        log(f"  {i}. score={hit.get('score', 0):.4f}")
        log(f"     chunk_id={hit['chunk_id']}")
        log(f"     content={hit['content'][:60]}...")
        log(f"     metadata={hit['metadata']}")

    log("\nSUCCESS: retriever 测试通过！")

except Exception as e:
    import traceback
    log(f"ERROR: 测试失败: {e}")
    traceback.print_exc()
    sys.exit(1)

f.close()
log("DONE")