"""
知识库文档加载与差异化分块模块
- 扫描 PDF 文档 → 类型识别 → 差异化分块 → 元数据提取 → 批量向量化 → 写入 Milvus
- 支持 --rebuild 参数一键重建索引
"""

import argparse
import os
import re
from typing import Dict, List

from langchain.text_splitter import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.rag import get_embedding_model
from app.rag.vector_store import vector_store

# 分块配置表：不同文档类型用不同参数，像给不同布料配不同剪刀
CHUNK_CONFIG = {
    "law":        {"chunk_size": 300, "chunk_overlap": 50},
    "regulation": {"chunk_size": 500, "chunk_overlap": 80},
    "case":       {"chunk_size": 800, "chunk_overlap": 120},
}

# 类型识别：按文件名关键词分类（与 4.1 的命名约定强绑定）
TYPE_KEYWORDS = {
    "law":        ("法", "条例"),
    "regulation": ("规程", "制度"),
    "case":       ("预案", "案例"),
}

# 目录分类映射：按分类目录名（NN_前缀）识别文档类型与分块参数
# 目录名 → (doc_type, chunk_size, chunk_overlap)
DIRECTORY_CHUNK_CONFIG = {
    "01_国家级_法律法规":     ("law", 300, 50),
    "02_国家级_行政法规":     ("law", 400, 60),
    "03_国家级_部门规章与标准": ("regulation", 500, 80),
    "04_省级_地方性法规":     ("law", 300, 50),
    "05_企业级_制度与规程":   ("regulation", 500, 80),
    "06_应急预案":           ("case", 800, 120),
    "07_典型事故案例":       ("case", 800, 120),
}

# 兜底：无法识别目录时按制度规程处理
DEFAULT_DIRECTORY_CONFIG = ("regulation", 500, 80)

KB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "knowledge_base")

def classify_doc_type(filename: str) -> str:
    """根据文件名关键词识别文档类型，返回 law/regulation/case。"""
    for doc_type, keywords in TYPE_KEYWORDS.items():
        if any(k in filename for k in keywords):
            return doc_type
    return "regulation"  # 兜底按制度规程处理


def resolve_directory_config(dirname: str):
    """按分类目录名解析 (doc_type, chunk_size, chunk_overlap)，无法识别时兜底。"""
    return DIRECTORY_CHUNK_CONFIG.get(dirname, DEFAULT_DIRECTORY_CONFIG)


def extract_metadata(filename: str, chunk_text: str, doc_type: str,
                     category: str = "", file_path: str = "") -> dict:
    """从文件名和 chunk 文本中提取溯源元数据。
    类比：给每块切好的内容贴「产地 + 货架号」标签，方便日后溯源。"""
    meta = {"source": filename, "doc_type": doc_type}
    if category:
        meta["category"] = category
    if file_path:
        meta["file_path"] = file_path

    # 章节：匹配「第X章 标题」
    m_chapter = re.search(r"第[一二三四五六七八九十]+章\s*[^\n]*", chunk_text)
    if m_chapter:
        meta["chapter"] = m_chapter.group(0).strip()

    # 条文号：匹配「第X条」
    m_article = re.search(r"第[一二三四五六七八九十百零0-9]+条", chunk_text)
    if m_article:
        meta["article"] = m_article.group(0)

    # 主题：取 chunk 首行（去掉章节/条文前缀）作为 topic
    first_line = chunk_text.strip().split("\n")[0]
    meta["topic"] = first_line[:30]
    return meta

def _extract_pdf_text(pdf_path: str) -> str:
    """用 pypdf 提取 PDF 全文（按页拼接）。"""
    reader = PdfReader(pdf_path)
    pages = []
    for page in reader.pages:
        text = page.extract_text() or ""
        pages.append(text)
    return "\n".join(pages)


def extract_document_text(file_path: str) -> str:
    """读取单个 PDF 文件全文（供「来源跳转查看原文」接口复用）。"""
    return _extract_pdf_text(file_path)

def _iter_pdf_paths(kb_dir: str):
    """递归扫描 KB_DIR 下所有子目录的 *.pdf，返回 (pdf_path, category) 列表。"""
    results = []
    for root, dirs, files in os.walk(kb_dir):
        category = os.path.basename(root)
        for f in sorted(files):
            if f.lower().endswith(".pdf"):
                results.append((os.path.join(root, f), category))
    return sorted(results, key=lambda x: x[0])


def load_documents(kb_dir: str = KB_DIR) -> List[Dict]:
    """递归扫描 knowledge_base 下所有子目录的 .pdf，按目录分类分块，
    返回带稳定 chunk_id 的 chunk 列表。"""
    chunks = []
    # sorted 保证遍历顺序确定，进而使下方 chunk_id 分配可复现
    for pdf_path, category in _iter_pdf_paths(kb_dir):
        filename = os.path.basename(pdf_path)
        doc_type, chunk_size, chunk_overlap = resolve_directory_config(category)

        text = _extract_pdf_text(pdf_path)

        # 跳过扫描件/空文本 PDF（pypdf 提取不出文本，避免产生空 chunk）
        if not text.strip():
            continue

        # 用该类型对应参数创建切分器
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", "；", "，", " "],  # 优先按段落/句号切
        )
        for piece in splitter.split_text(text):
            chunks.append({
                "text": piece,
                "metadata": extract_metadata(
                    filename, piece, doc_type,
                    category=category, file_path=pdf_path,
                ),
            })

    # 统一分配稳定 chunk_id，供 BM25（内存）与 Milvus（向量库）对齐
    # 注意：chunk 数量级可能上万（682 份 PDF），用 05d 保证编号位数充足
    for i, c in enumerate(chunks, 1):
        c["chunk_id"] = f"chunk_{i:05d}"
    return chunks

def build_index(rebuild: bool = False) -> int:
    """加载文档 → 批量向量化 → 写入 Milvus。rebuild=True 时先清空重建。"""
    if rebuild:
        vector_store.rebuild()          # 删除旧 Collection 并重建

    chunks = load_documents()
    chunk_ids = [c["chunk_id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metas = [c["metadata"] for c in chunks]

    embeddings = get_embedding_model().embed_documents(texts)  # GPU 批量向量化
    vector_store.add_documents(chunk_ids, texts, embeddings, metas)  # 写入 Milvus
    return len(chunks)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild", action="store_true", help="一键重建索引")
    args = parser.parse_args()
    n = build_index(rebuild=args.rebuild)
    print(f"索引构建完成，共写入 {n} 个 chunk")