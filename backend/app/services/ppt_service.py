"""PPT大纲生成服务 - 复用chat_service的LLM能力生成PPT大纲和内容

注意：PPT 大纲/逐页内容为长文本（10 页大纲 JSON 约 1500+ tokens），
chat_service.stream_chat 硬编码 max_tokens=1024 会截断输出，
故本服务复用其 MODELS 双模型容灾配置，另以更大的 max_tokens 做长文生成。
"""

import asyncio
import json
import re
from typing import Dict, List, Optional

from loguru import logger

from app.core.response import BizException
from app.rag.retriever import retriever
from app.services.chat_service import MODELS, _build_client, build_messages


class PPTService:
    """PPT大纲和内容生成服务"""

    async def _llm_generate(self, prompt: str, retrieved_docs: list, max_tokens: int) -> str:
        """长文生成（非流式聚合全部 token）。

        与 chat_service.stream_chat 同源（MODELS 主备容灾），仅调大 max_tokens
        以容纳完整大纲/逐页内容；主模型失败自动切换备用模型。
        """
        messages = build_messages([], prompt, retrieved_docs)

        last_error = None
        for name in ("primary", "fallback"):
            cfg = MODELS[name]
            if not cfg["api_key"]:
                last_error = RuntimeError(f"{name} 模型缺少 API Key")
                continue
            try:
                client = _build_client(cfg)
                stream = await client.chat.completions.create(
                    model=cfg["model"],
                    messages=messages,
                    stream=True,
                    temperature=0.1,
                    max_tokens=max_tokens,
                )
                full = ""
                async for chunk in stream:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        full += delta
                return full
            except Exception as e:
                last_error = e
                continue

        raise BizException(3001, f"AI服务调用失败: {last_error}")

    async def generate_outline(
        self,
        theme: str,
        keywords: Optional[List[str]] = None,
        template: str = "business_blue",
        slide_count: int = 10,
        extra_requirements: str = ""
    ) -> Dict:
        """生成PPT大纲（一次性返回JSON）"""

        # 参数校验
        if not theme or not theme.strip():
            raise BizException(4001, "PPT主题不能为空")

        # 页数越界自动修正到 [5, 20]（契约：slide_count 越界自动修正并提示）
        if slide_count is None:
            slide_count = 10
        original = slide_count
        slide_count = max(5, min(20, slide_count))
        if slide_count != original:
            logger.info("PPT 页数越界已修正: {} -> {}", original, slide_count)

        # 构建Prompt
        prompt = self._build_outline_prompt(
            theme=theme,
            keywords=keywords or [],
            template=template,
            slide_count=slide_count,
            extra_requirements=extra_requirements
        )

        # 使用RAG增强（可选）：知识片段注入 Prompt，让大纲贴合实际安全知识
        retrieved_docs = retriever.retrieve(query=theme, top_k=3)

        # 长文生成（max_tokens=4096，容纳完整大纲 JSON）
        full_response = await self._llm_generate(prompt, retrieved_docs, max_tokens=4096)

        # 解析JSON并校验结构（LLM 可能返回纯 JSON 或 ```json 代码块包裹，做容错提取）
        outline_data = self._extract_json(full_response)
        if outline_data is None:
            logger.error("PPT outline JSON 解析失败，原始返回头部: {}", full_response[:800])
            raise BizException(3003, "PPT大纲生成失败：AI返回格式不正确")

        # 校验大纲结构
        if not self._validate_outline(outline_data, slide_count):
            raise BizException(3003, "PPT大纲生成失败：大纲结构不完整")

        return outline_data

    @staticmethod
    def _extract_json(text: str):
        """从 LLM 返回文本中提取 JSON 对象（兼容 ```json 代码块 / 前后缀说明）。"""
        if not text:
            return None

        # 1) 直接解析
        try:
            return json.loads(text)
        except (json.JSONDecodeError, ValueError):
            pass

        # 2) 提取 ```json ... ``` 代码块
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if m:
            try:
                return json.loads(m.group(1).strip())
            except (json.JSONDecodeError, ValueError):
                pass

        # 3) 提取首个平衡花括号块 { ... }
        start = text.find("{")
        if start != -1:
            depth = 0
            for i in range(start, len(text)):
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start:i + 1])
                        except (json.JSONDecodeError, ValueError):
                            break

        # 4) 容错：LLM 常在 content 字符串值内输出裸换行，导致 JSON 非法；
        #    将字符串值内的裸换行转义为 \n 后重试（引号外换行不受影响）。
        fixed = PPTService._escape_bare_newlines(text)
        for candidate in (fixed,):
            try:
                return json.loads(candidate)
            except (json.JSONDecodeError, ValueError):
                pass
            m = re.search(r"```(?:json)?\s*([\s\S]*?)```", candidate)
            if m:
                try:
                    return json.loads(m.group(1).strip())
                except (json.JSONDecodeError, ValueError):
                    pass
        return None

    @staticmethod
    def _escape_bare_newlines(s: str) -> str:
        """将 JSON 字符串值（双引号内）的裸换行转义为 \\n，修复 LLM 输出。"""
        out = []
        in_str = False
        escape = False
        i = 0
        while i < len(s):
            c = s[i]
            if escape:
                out.append(c)
                escape = False
                i += 1
                continue
            if c == "\\":
                out.append(c)
                escape = True
                i += 1
                continue
            if c == '"':
                out.append(c)
                in_str = not in_str
                i += 1
                continue
            if in_str and c in "\r\n":
                # 归一化 \r\n / \r / \n 为 \n
                if c == "\r":
                    if i + 1 < len(s) and s[i + 1] == "\n":
                        i += 2
                    else:
                        i += 1
                else:
                    i += 1
                out.append("\\n")
                continue
            out.append(c)
            i += 1
        return "".join(out)
    
    def _build_outline_prompt(
        self,
        theme: str,
        keywords: List[str],
        template: str,
        slide_count: int,
        extra_requirements: str
    ) -> str:
        """构建大纲生成Prompt"""
        
        template_desc = {
            "business_blue": "蜀道商务蓝（正式汇报风格）",
            "safety_orange": "安全警示橙（安全培训风格）",
            "tech_green": "科技极简（技术交流风格）"
        }.get(template, "商务风格")
        
        keywords_str = "，".join(keywords) if keywords else "无特别要求"
        
        prompt = f"""请为"{theme}"主题的{slide_count}页PPT生成详细大纲。
模板类型：{template_desc}
附加关键词：{keywords_str}
额外要求：{extra_requirements}

请严格按照以下JSON格式返回大纲：

{{
  "title": "PPT标题",
  "slides": [
    {{
      "index": 1,
      "title": "页面标题",
      "layout": "布局类型",
      "content": "页面详细内容（包含要点和说明）"
    }}
  ]
}}

布局类型说明：
- title: 封面页
- contents: 目录页
- content: 内容页（单栏）
- two_content: 内容页（双栏）
- end: 结束页

要求：
1. 标题要简洁明了，体现主题
2. 内容要专业准确，包含要点和详细说明
3. 布局要根据内容类型合理选择
4. 总页数控制在{slide_count}页左右
5. 内容要符合安全生产的专业要求

请直接返回JSON格式，不要包含其他说明文字。"""

        return prompt
    
    def _validate_outline(self, outline_data: Dict, expected_slide_count: int) -> bool:
        """校验大纲结构完整性"""
        if not isinstance(outline_data, dict):
            return False
        
        if "title" not in outline_data or not outline_data["title"]:
            return False
        
        if "slides" not in outline_data or not isinstance(outline_data["slides"], list):
            return False
        
        # 检查slides结构
        for slide in outline_data["slides"]:
            if not isinstance(slide, dict):
                return False
            
            required_fields = ["index", "title", "layout", "content"]
            for field in required_fields:
                if field not in slide or not slide[field]:
                    return False
            
            # 检查布局类型是否合法
            valid_layouts = ["title", "contents", "content", "two_content", "end"]
            if slide["layout"] not in valid_layouts:
                return False
        
        # 检查页数大致符合预期
        actual_slide_count = len(outline_data["slides"])
        if abs(actual_slide_count - expected_slide_count) > 3:
            return False
        
        return True
    
    async def generate_slide_content(
        self,
        outline_title: str,
        all_titles: List[str],
        slide: Dict
    ) -> str:
        """为单个slide生成详细内容"""
        
        # 构建内容生成Prompt
        prompt = f"""为PPT页面生成详细内容。

PPT标题：{outline_title}
当前页面：{slide['title']}（{slide['layout']}布局）
所有页面标题：{', '.join(all_titles)}

请为当前页面生成详细内容要求：
1. 内容要专业、准确、实用
2. 要点清晰，层次分明
3. 语言简洁，避免冗长
4. 符合安全生产的专业要求
5. 根据布局类型调整内容密度

当前页面内容要求：
{slide['content']}

请直接返回详细内容，不要包含标题或其他说明文字。"""

        # 使用RAG增强（可选）
        query = f"{outline_title} {slide['title']}"
        retrieved_docs = retriever.retrieve(query=query, top_k=2)

        # 长文生成（单页详细内容）
        full_response = await self._llm_generate(prompt, retrieved_docs, max_tokens=2048)

        return full_response.strip()
    
    async def generate_all_slide_contents(
        self,
        outline: Dict,
        batch_size: int = 3
    ) -> List[str]:
        """批量生成所有slide内容"""
        slides = outline["slides"]
        all_titles = [slide["title"] for slide in slides]
        results = []
        
        # 分批并发生成
        for i in range(0, len(slides), batch_size):
            batch = slides[i:i + batch_size]
            tasks = []
            
            for slide in batch:
                task = self.generate_slide_content(
                    outline_title=outline["title"],
                    all_titles=all_titles,
                    slide=slide
                )
                tasks.append(task)
            
            # 并发执行当前批次
            batch_results = await asyncio.gather(*tasks)
            results.extend(batch_results)
        
        return results