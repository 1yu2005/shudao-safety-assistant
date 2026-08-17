"""PPT大纲生成服务 - 复用 LLM 能力生成PPT大纲和内容

注意：PPT 大纲/逐页内容为长文本（10 页大纲 JSON 约 1500+ tokens），
llm_service 非流式调用默认 max_tokens 可按需调大，主备模型容灾与
成本记录统一由 llm_service 收敛（F10）。
"""

import asyncio
import json
import re
from typing import Dict, List, Optional

from loguru import logger

from app.core.response import BizException
from app.rag.retriever import retriever
from app.services.chat_service import build_messages


class PPTService:
    """PPT大纲和内容生成服务"""

    async def _llm_generate(self, prompt: str, retrieved_docs: list, max_tokens: int,
                            scene: str = "ppt_outline") -> str:
        """长文生成（F10：统一走 llm_service.llm_chat_completion）。

        调大 max_tokens 以容纳完整大纲/逐页内容；主模型失败自动切换备用模型；
        token 用量与成本自动写入 LlmCallLog。
        """
        messages = build_messages([], prompt, retrieved_docs)
        from app.services.llm_service import llm_chat_completion

        try:
            return await llm_chat_completion(
                messages, scene=scene, max_tokens=max_tokens
            )
        except RuntimeError as e:
            raise BizException(3001, f"AI服务调用失败: {e}")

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

        # 长文生成（max_tokens=8192：10+ 页详细大纲 + 视觉字段可能超过 4096，被截断即 JSON 非法）
        # F10 缓存：相同 prompt 命中 Redis 直接复用，避免重复计费（仅缓存解析成功的响应）
        from app.services.llm_service import get_llm_cache, set_llm_cache

        cached = await get_llm_cache("ppt_outline", prompt)
        full_response = cached if cached else await self._llm_generate(
            prompt, retrieved_docs, max_tokens=8192, scene="ppt_outline"
        )

        # 解析JSON（LLM 可能返回纯 JSON 或 ```json 代码块包裹，做容错提取）
        outline_data = self._extract_json(full_response)

        # 首次解析失败：LLM 可能返回截断/含多余字符的非标准 JSON，追加纠正提示重试一次
        if outline_data is None:
            retry_prompt = (
                prompt
                + "\n\n【纠正】你上一次返回的内容不是完整合法的 JSON（可能被截断或包含多余字符）。"
                "请重新输出，只返回一个完整的合法 JSON 对象，不要使用 Markdown 代码块、不要添加解释文字，"
                "且必须以 } 结束。"
            )
            full_response = await self._llm_generate(
                retry_prompt, retrieved_docs, max_tokens=8192, scene="ppt_outline"
            )
            outline_data = self._extract_json(full_response)
            if outline_data is not None:
                await set_llm_cache("ppt_outline", prompt, full_response)
        elif not cached:
            # 未命中缓存且首次解析成功：写缓存供后续复用
            await set_llm_cache("ppt_outline", prompt, full_response)

        if outline_data is None:
            logger.error(
                "PPT outline JSON 解析失败，返回长度: {}，原始返回头部: {}",
                len(full_response or ""),
                (full_response or "")[:800],
            )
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
        try:
            return json.loads(fixed)
        except (json.JSONDecodeError, ValueError):
            pass
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", fixed)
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

请严格按照以下JSON格式返回大纲（除index/title/layout/content外的字段均为可选，可省略）：

{{
  "title": "PPT标题",
  "slides": [
    {{
      "index": 1,
      "title": "页面标题",
      "layout": "布局类型",
      "content": "页面详细内容（包含要点和说明）",
      "image_prompt": "文生图提示词（封面/背景图用，非必填，越具体越好）",
      "image_position": "none/left/right/full/top/bottom（图片位置，默认none）",
      "accent_color": "十六进制颜色如#C05A00（该页强调色，覆盖模板默认，非必填）",
      "background_style": "flat/gradient/color_block（页面背景风格，默认flat）",
      "emphasis_points": ["要点1", "要点2"]（该页要点列表，渲染为卡片，非必填）
    }}
  ]
}}

布局类型说明：
- title: 封面页
- contents: 目录页
- content: 内容页（单栏）
- two_content: 内容页（双栏）
- end: 结束页
- split: 图文分栏（左文右图或左图右文，适合有配图的内容）
- quote: 引用/金句页（大字号突出展示结论或口号）
- data: 数据/统计页（第一行为大数字，其余为说明文字）
- profile: 人物/角色介绍页（第一行姓名、第二行职位、其余为简介）
- comparison: 对比页（左侧内容 + "---" + 右侧内容，左右色块对比）

要求：
1. title ≤ 12字，言简意赅
2. content 正文 ≤ 60字/页（不含标题），避免空泛套话
3. 布局要根据内容类型合理选择
   - 封面用 title，目录用 contents，纯文字内容用 content
   - 图文混用用 split，金句/结论用 quote，统计数据用 data
   - 介绍人物用 profile，对比变化用 comparison
4. 如有封面图需求，封面页加 image_prompt（越具体越好）
5. 如需强调色，可在 accent_color 指定十六进制颜色
6. 总页数控制在{slide_count}页左右
7. 内容要符合安全生产的专业要求
8. content 中禁止使用任何 Markdown 符号（如 **、*、#、| 管道符、---），
   板块标题单独一行（如"直接原因"），多板块之间用空行分隔；
   如需强调可用【警告】或【重点】开头
9. 案例分析页面：标题用「XXX事故案例分析」格式（≤12字），
   事故详细描述放在 content 正文中，不要放在 title 位置
10. content 第一行应是板块标题或要点开头，不要放长段落（超20字）

请直接返回JSON格式，不要包含其他说明文字。"""

        return prompt
    
    def _validate_outline(self, outline_data: Dict, expected_slide_count: int) -> bool:
        """校验大纲结构完整性（5.5：新增可选视觉字段仅做宽松格式校验）"""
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
            
            # 检查布局类型是否合法（5.7：白名单扩展为 10 种布局）
            valid_layouts = [
                "title", "contents", "content", "two_content", "end",
                "split", "quote", "data", "profile", "comparison"
            ]
            if slide["layout"] not in valid_layouts:
                return False

            # ===== 5.5 新增字段宽松校验（可选，缺失不报错）=====
            # image_position 若存在，必须是预设位置之一
            if "image_position" in slide:
                valid_positions = ["none", "left", "right", "full", "top", "bottom"]
                if slide["image_position"] not in valid_positions:
                    return False
            # background_style 若存在，必须是预设风格之一
            if "background_style" in slide:
                valid_styles = ["flat", "gradient", "color_block"]
                if slide["background_style"] not in valid_styles:
                    return False
            # emphasis_points 若存在，必须是列表
            if "emphasis_points" in slide:
                if not isinstance(slide["emphasis_points"], list):
                    return False
            # accent_color 若存在，必须是 #RRGGBB 十六进制格式
            if "accent_color" in slide and slide["accent_color"]:
                if not re.match(r"^#[0-9A-Fa-f]{6}$", slide["accent_color"]):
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
        full_response = await self._llm_generate(
            prompt, retrieved_docs, max_tokens=2048, scene="ppt_content"
        )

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