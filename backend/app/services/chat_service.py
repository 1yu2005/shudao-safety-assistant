"""
LLM 编排服务 — System Prompt 构建、多轮上下文压缩、双模型容灾切换与流式生成。

职责：
1. 构建安全助手 System Prompt（角色职责 + 引用约束 + 回答格式）
2. 组装 messages：System + 最近 5 轮历史 + 带检索资料的用户消息
3. 流式生成：委托 llm_service.llm_stream（F10 统一封装，含双模型容灾 + 成本记录）
"""
from typing import AsyncGenerator

# ---------- System Prompt ----------
SYSTEM_PROMPT = """你是「蜀道安全助手」，一名安全生产领域的专业问答助手。

## 你的职责
基于提供的安全生产知识库内容，回答用户关于法规条文、作业规程、应急预案、
事故案例的安全问题，帮助用户识别风险、规避隐患。

## 回答规则
1. 只依据【参考资料】回答，不编造条文号、数据或案例。
2. 若参考资料无法覆盖用户问题，明确说明「知识库暂无相关内容」。
3. 引用条文时标注来源（如《安全生产法》第21条）。
4. 回答简洁、结构化，先结论后依据，必要时分点。
5. 不要在回答末尾输出「仅供参考」「不能替代专业咨询」等免责声明或安全提示语，
   系统会统一在回答末尾追加，你重复输出会造成内容重复。
"""

# ---------- 多轮上下文压缩 ----------
MAX_CONTEXT_TURNS = 5   # 仅保留最近 5 轮对话

# ---------- AI 回答免责声明（H3） ----------
# 每个 AI 回答末尾附带，并随回答原文一并落库（可追溯）。
DISCLAIMER = "\n\n---\n> *AI 回答仅供参考，不能替代专业安全咨询。*"


def build_messages(history: list[dict], user_query: str,
                   retrieved_docs: list[dict]) -> list[dict]:
    """组装 messages：System + 最近5轮历史 + 带检索资料的用户消息。
    类比：像开会只带最近几页纪要，太久远的内容先归档。"""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    recent = history[-(MAX_CONTEXT_TURNS * 2):]      # 5 轮 = 10 条消息
    for m in recent:
        messages.append({"role": m["role"], "content": m["content"]})

    # 检索资料拼入用户消息，让模型「带着资料回答」
    context = format_retrieved_docs(retrieved_docs)
    user_content = f"【参考资料】\n{context}\n\n【用户问题】\n{user_query}"
    messages.append({"role": "user", "content": user_content})
    return messages


def format_retrieved_docs(docs: list[dict]) -> str:
    """把检索片段格式化为带编号的资料块，标注来源。"""
    lines = []
    for i, d in enumerate(docs, 1):
        src = d.get("metadata", {}).get("source", "未知来源")
        lines.append(f"[{i}] 来源《{src}》\n{d['content']}")
    return "\n\n".join(lines)


# ---------- 流式生成（F10：统一走 llm_service，含容灾/用量记录） ----------
async def stream_chat(messages: list[dict], user_id: int | None = None) -> AsyncGenerator[str, None]:
    """异步流式生成（F10 统一入口，委托 llm_service.llm_stream）。

    主模型失败自动切换备模型（主备容灾逻辑已收敛到 llm_service），
    流结束后由 llm_service 记录 token 用量与成本（LlmCallLog）。
    """
    from app.services.llm_service import llm_stream

    async for token in llm_stream(messages, scene="chat", user_id=user_id):
        yield token
