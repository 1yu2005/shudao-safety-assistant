# -*- coding: utf-8 -*-
"""构建检索评估测试集 test_set.json。

方法：
1. 从子库 chunk 中按 doc_type 分层选取 1/2/3 chunk 组（同一文档相邻 chunk 视为语义相关组）
2. 用 LLM（qwen-plus）基于组内 chunk 内容生成真实用户问句作为 query
3. 输出 test_set.json：{query, expected_chunks, doc_type, answer}

规模：1/2/3 chunk 组各 ≥34，合计 ≥102 对，覆盖 law/regulation/case。
"""
import asyncio, json, os, random, sys

sys.path.insert(0, r"D:\AI_Course\project2\shudao-safety-assistant\backend")
from openai import AsyncOpenAI

from app.core.config import settings

SUB_KB = r"C:\Users\20334\AppData\Roaming\Tencent\Marvis\User\oAN1i2eQrcxupTkvZxpjs72_njos\workspace\conv_1a00ece77d8_b43040bb821b\temp\kb_sub.json"
OUT = r"D:\AI_Course\project2\shudao-safety-assistant\rag_eval\test_set.json"

client = AsyncOpenAI(
    api_key=settings.DASHSCOPE_API_KEY,
    base_url=settings.DASHSCOPE_BASE_URL,
)

LLM_MODEL = settings.LLM_MODEL

# 同文档内相邻 chunk 视为语义相关（同一文件、连续 chunk_id）
def group_adjacent(chunks, n):
    """按 (source) 分组后取连续 n 个 chunk 的滑动窗口，返回 [(chunk_id列表, 文本列表)]。"""
    by_src = {}
    for c in chunks:
        src = c["metadata"].get("source", "?")
        by_src.setdefault(src, []).append(c)
    groups = []
    for src, clist in by_src.items():
        clist.sort(key=lambda x: x["chunk_id"])
        for i in range(len(clist) - n + 1):
            sel = clist[i:i + n]
            groups.append(([c["chunk_id"] for c in sel], [c["text"] for c in sel]))
    return groups


async def gen_query(texts, doc_type, source):
    """LLM 基于 chunk 文本生成一个真实用户会问的安全问题。"""
    prompt = (
        "你是一名安全生产领域的专家。下面是从安全知识库文档中截取的一段内容"
        f"（来源：{source}，类型：{doc_type}）。\n"
        "请根据这段内容，生成一个【施工/安全生产从业人员会自然提出的问题】。\n"
        "要求：\n"
        "1. 问题要覆盖该内容的核心要点，但不要直接照抄原文句子；\n"
        "2. 用口语化、真实的提问口吻；\n"
        "3. 只输出问题本身，不要任何前缀、解释或引号。\n\n"
        "内容：\n" + "\n---\n".join(texts)
    )
    resp = await client.chat.completions.create(
        model=LLM_MODEL,   # = settings.LLM_MODEL = "qwen-plus"
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=128,
    )
    return (resp.choices[0].message.content or "").strip().strip('"').strip("“”")


async def build():
    with open(SUB_KB, encoding="utf-8") as f:
        chunks = json.load(f)

    by_type = {}
    for c in chunks:
        by_type.setdefault(c["metadata"].get("doc_type", "?"), []).append(c)
    print("by_type:", {k: len(v) for k, v in by_type.items()}, flush=True)

    # 构造 1/2/3 chunk 组，按 doc_type 分层均衡取样
    plans = {1: [], 2: [], 3: []}
    rng = random.Random(42)
    for doc_type, clist in by_type.items():
        for n in (1, 2, 3):
            groups = group_adjacent(clist, n)
            rng.shuffle(groups)
            plans[n].extend(groups[:14])  # 每类 14 组 × 3 类 = 42 组/档

    # 每档目标 ≥34：从各类再补齐
    # 已有 3 类 × 14 = 42 组/档，已满足 ≥34，直接截断到 34 均衡样本
    testset = []
    qid = 0
    for n in (1, 2, 3):
        groups = plans[n][:34]
        for cids, texts in groups:
            src = next(c["metadata"].get("source", "?") for c in chunks if c["chunk_id"] == cids[0])
            dtype = next(c["metadata"].get("doc_type", "?") for c in chunks if c["chunk_id"] == cids[0])
            query = await gen_query(texts, dtype, src)
            qid += 1
            testset.append({
                "id": f"q{qid:03d}",
                "n_chunks": n,
                "query": query,
                "expected_chunks": cids,
                "doc_type": dtype,
                "source": src,
                "answer_texts": texts,
            })
            print(f"[{qid:03d}] n={n} {dtype} {query[:50]}", flush=True)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(testset, f, ensure_ascii=False, indent=2)

    cnt = {1: 0, 2: 0, 3: 0}
    for t in testset:
        cnt[t["n_chunks"]] += 1
    print(f"DONE total={len(testset)} by_n={cnt} saved={OUT}", flush=True)


if __name__ == "__main__":
    asyncio.run(build())
