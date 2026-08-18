# -*- coding: utf-8 -*-
"""RAG 检索链路离线评估脚本。

评估对象：backend/app/rag/retriever.py 的检索流水线
（向量召回 + BM25 -> RRF 融合，线上另有 Reranker 精排 + 阈值 0.3 过滤）。

评估范围（内存受限场景）：
- vector  : 向量召回 top20（Milvus 全库索引）
- bm25    : 关键词召回 top20（子库 376 chunks 构建）
- rrf     : 双路 RRF 融合 top10
- 备注    : Reranker 精排与阈值过滤阶段因本机内存受限（embedding+reranker
            同时加载触发 OSError 1455）未纳入本次评估，报告中有说明。

指标：Hit@k（k=1/3/5）、Recall@k（k=1/3/5）、MRR。
分组：全量 / 按 n_chunks(1/2/3) / 按 doc_type(law/regulation/case)。

输出：report.md（与 test_set.json 同目录）。
"""
import json, math, os, sys, time

sys.path.insert(0, r"D:\AI_Course\project2\shudao-safety-assistant\backend")
from app.rag.retriever import HybridRetriever
from app.rag import get_embedding_model

HERE = os.path.dirname(os.path.abspath(__file__))
SUB_KB = r"C:\Users\20334\AppData\Roaming\Tencent\Marvis\User\oAN1i2eQrcxupTkvZxpjs72_njos\workspace\conv_1a00ece77d8_b43040bb821b\temp\kb_sub.json"
TEST = os.path.join(HERE, "test_set.json")
OUT = os.path.join(HERE, "report.md")

STAGES = ["vector", "bm25", "rrf"]
KS = [1, 3, 5]


def _norm(v):
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


class LocalVectorIndex:
    """子库内存向量索引：与 BM25 使用同一检索池（376 chunks），公平对比各阶段。"""

    def __init__(self, chunks):
        t0 = time.time()
        emb = get_embedding_model()
        texts = [c["text"] for c in chunks]
        self.chunk_ids = [c["chunk_id"] for c in chunks]
        self.texts = texts
        self.metas = [c["metadata"] for c in chunks]
        self.vecs = [_norm(emb.embed_query(t)) for t in texts]
        print(f"Local vector index built: {len(chunks)} chunks in {time.time()-t0:.0f}s", flush=True)

    def search(self, query, top_k=20):
        q = _norm(get_embedding_model().embed_query(query))
        sims = [(i, sum(a * b for a, b in zip(q, self.vecs[i]))) for i in range(len(self.vecs))]
        sims.sort(key=lambda x: x[1], reverse=True)
        return [
            {"chunk_id": self.chunk_ids[i], "content": self.texts[i],
             "metadata": self.metas[i], "score": s}
            for i, s in sims[:top_k]
        ]


def eval_query(hits, expected):
    """返回 (hit_flags, recall, mrr)：hit_flags 为各 k 是否命中；recall 为各 k 召回率；mrr。"""
    exp = set(expected)
    ranked_ids = [h["chunk_id"] for h in hits]
    hit_flags, recalls, mrr = {}, {}, 0.0
    for k in KS:
        top = ranked_ids[:k]
        hit = any(cid in exp for cid in top)
        hit_flags[k] = int(hit)
        recalls[k] = len(exp & set(top)) / len(exp)
    for rank, cid in enumerate(ranked_ids, start=1):
        if cid in exp:
            mrr = 1.0 / rank
            break
    return hit_flags, recalls, mrr


def aggregate(rows):
    """rows: [(stage, n_chunks, doc_type, hit_flags, recalls, mrr)] -> 分组指标 dict"""
    groups = {"ALL": []}
    for r in rows:
        groups.setdefault("ALL", []).append(r)
        groups.setdefault(f"n={r[1]}", []).append(r)
        groups.setdefault(f"type={r[2]}", []).append(r)
    result = {}
    for gname, gr in groups.items():
        by_stage = {}
        for stage in {r[0] for r in gr}:
            items = [r for r in gr if r[0] == stage]
            if not items:
                continue
            n = len(items)
            hit = {k: sum(r[3][k] for r in items) / n for k in KS}
            recall = {k: sum(r[4][k] for r in items) / n for k in KS}
            mrr = sum(r[5] for r in items) / n
            by_stage[stage] = {"n": n, "hit": hit, "recall": recall, "mrr": mrr}
        result[gname] = by_stage
    return result


def main():
    with open(SUB_KB, encoding="utf-8") as f:
        chunks = json.load(f)
    with open(TEST, encoding="utf-8") as f:
        testset = json.load(f)

    t0 = time.time()
    r = HybridRetriever(chunks=chunks)
    print(f"BM25 built: {len(chunks)} chunks in {time.time()-t0:.1f}s", flush=True)
    lv = LocalVectorIndex(chunks)

    rows = []
    milvus_rows = []  # 线上全库向量（Milvus）参考指标
    for i, item in enumerate(testset):
        q = item["query"]
        expected = item["expected_chunks"]
        v = lv.search(q, top_k=20)          # 子库内存向量（主评估）
        try:
            vm = r._vector_search(q, top_k=20)  # 线上 Milvus 全库（参考）
        except Exception as e:
            vm = []
            print(f"WARN milvus fail {item['id']}: {e}", flush=True)
        b = r._bm25_search(q, top_k=20)
        fused = r._rrf(v, b)[:10]
        stage_hits = {"vector": v, "bm25": b, "rrf": fused}
        for stage in STAGES:
            hf, rec, mrr = eval_query(stage_hits[stage], expected)
            rows.append((stage, item["n_chunks"], item["doc_type"], hf, rec, mrr))
        hf, rec, mrr = eval_query(vm, expected)
        milvus_rows.append(("milvus_ref", item["n_chunks"], item["doc_type"], hf, rec, mrr))
        if (i + 1) % 20 == 0 or i == len(testset) - 1:
            print(f"progress {i+1}/{len(testset)} {time.time()-t0:.0f}s", flush=True)

    agg = aggregate(rows)
    agg_milvus = aggregate(milvus_rows)

    lines = []
    lines.append("# RAG 检索链路离线评估报告")
    lines.append("")
    lines.append(f"- 评估时间：{time.strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 测试集：`rag_eval/test_set.json`（{len(testset)} 条：1/2/3 chunk 各 {sum(1 for t in testset if t['n_chunks']==1)}/{sum(1 for t in testset if t['n_chunks']==2)}/{sum(1 for t in testset if t['n_chunks']==3)}）")
    lines.append(f"- 检索池：向量与 BM25 均为评估子库 376 chunks（law 181 / regulation 68 / case 127），保证各阶段同一检索池公平对比")
    lines.append("- 评估阶段：vector（向量 top20）、bm25（关键词 top20）、rrf（双路融合 top10）")
    lines.append("- 说明：Reranker 精排 + 阈值 0.3 过滤阶段因内存受限（embedding+reranker 同时加载触发 OSError 1455）未纳入本次评估。")
    lines.append("- 参考：线上真实向量检索走 Milvus 全库索引（682 份文档），另附参考指标见文末。")
    lines.append("")
    lines.append("## 总体指标")
    lines.append("")
    lines.append("| 阶段 | Hit@1 | Hit@3 | Hit@5 | Recall@1 | Recall@3 | Recall@5 | MRR |")
    lines.append("|---|---|---|---|---|---|---|---|")
    allagg = agg["ALL"]
    for stage in STAGES:
        s = allagg.get(stage)
        if not s:
            continue
        lines.append(
            f"| {stage} | {s['hit'][1]*100:.1f}% | {s['hit'][3]*100:.1f}% | {s['hit'][5]*100:.1f}% "
            f"| {s['recall'][1]*100:.1f}% | {s['recall'][3]*100:.1f}% | {s['recall'][5]*100:.1f}% | {s['mrr']:.3f} |"
        )
    lines.append("")

    for gname in sorted(agg, key=lambda x: (0 if x == "ALL" else 1, x)):
        if gname == "ALL":
            continue
        lines.append(f"## 分组：{gname}")
        lines.append("")
        lines.append("| 阶段 | Hit@1 | Hit@3 | Hit@5 | Recall@1 | Recall@3 | Recall@5 | MRR |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for stage in STAGES:
            s = agg[gname].get(stage)
            if not s:
                continue
            lines.append(
                f"| {stage} | {s['hit'][1]*100:.1f}% | {s['hit'][3]*100:.1f}% | {s['hit'][5]*100:.1f}% "
                f"| {s['recall'][1]*100:.1f}% | {s['recall'][3]*100:.1f}% | {s['recall'][5]*100:.1f}% | {s['mrr']:.3f} |"
            )
        lines.append("")

    # 线上 Milvus 全库向量参考
    lines.append("## 参考：线上 Milvus 全库向量检索指标")
    lines.append("")
    lines.append("> 线上向量召回基于 Milvus 全库索引（682 份文档），测试集仅覆盖子库 9 份文档，"
                 "故命中天然偏低，仅作线上行为参考，不作为各阶段算法优劣对比依据。")
    lines.append("")
    lines.append("| 阶段 | Hit@1 | Hit@3 | Hit@5 | Recall@1 | Recall@3 | Recall@5 | MRR |")
    lines.append("|---|---|---|---|---|---|---|---|")
    ms = agg_milvus["ALL"].get("milvus_ref")
    if ms:
        lines.append(
            f"| milvus_ref | {ms['hit'][1]*100:.1f}% | {ms['hit'][3]*100:.1f}% | {ms['hit'][5]*100:.1f}% "
            f"| {ms['recall'][1]*100:.1f}% | {ms['recall'][3]*100:.1f}% | {ms['recall'][5]*100:.1f}% | {ms['mrr']:.3f} |"
        )
    lines.append("")

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"DONE total={len(testset)} elapsed={time.time()-t0:.0f}s saved={OUT}", flush=True)
    # 控制台摘要
    for gname in ["ALL", "n=1", "n=2", "n=3"]:
        if gname not in agg:
            continue
        print(f"== {gname} ==", flush=True)
        for stage in STAGES + (["milvus_ref"] if gname == "ALL" else []):
            s = agg[gname].get(stage) or agg_milvus[gname].get(stage)
            if not s:
                continue
            print(f"  {stage}: H1={s['hit'][1]*100:.1f}% H3={s['hit'][3]*100:.1f}% H5={s['hit'][5]*100:.1f}% "
                  f"R1={s['recall'][1]*100:.1f}% R3={s['recall'][3]*100:.1f}% R5={s['recall'][5]*100:.1f}% MRR={s['mrr']:.3f}", flush=True)


if __name__ == "__main__":
    main()
