"""PPT文件生成服务 - 使用python-pptx渲染PPT

职责：
1. 按 template_mapping.json 选母版布局填入文本（字体/字号/颜色/对齐）
2. 文本溢出处理：动态缩减字号（最小 10pt）→ 仍溢出则截断 + 省略号
3. 每页右下角渲染页码（10pt 灰色）
"""

from pathlib import Path
from typing import Dict, List

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn

from app.core.config import settings
from app.core.response import BizException
from app.services.ppt_template_service import PPTTemplateService

# ---------- 渲染规则配色（开发流程 5.3.3） ----------
COLOR_TITLE = RGBColor(0x1A, 0x3C, 0x6E)   # 蜀道蓝（大标题）
COLOR_SUBTITLE = RGBColor(0x2B, 0x5A, 0x9F)  # 小标题蓝
COLOR_BODY = RGBColor(0x33, 0x33, 0x33)    # 正文深灰
COLOR_WARNING = RGBColor(0xC0, 0x00, 0x00)  # 重点/警告红
COLOR_PAGE = RGBColor(0x99, 0x99, 0x99)    # 页码灰
FONT_NAME = "微软雅黑"

MIN_FONT_SIZE = 10        # 溢出缩减字号的下限
TITLE_FONT_SIZE = 32      # 标题字号（契约：32pt）
BODY_FONT_SIZE = 18       # 正文字号（契约：18pt）


class PPTGenerator:
    """PPT文件生成器"""

    def __init__(self):
        self.template_service = PPTTemplateService()
        self.output_dir = Path(settings.PPT_OUTPUT_DIR)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    # ---------- 主入口 ----------
    def generate_ppt(
        self,
        project_id: int,
        user_id: int,
        outline: Dict,
        template_id: str = "business_blue"
    ) -> str:
        """按大纲渲染 PPT 文件，返回生成文件的绝对路径"""
        # 验证模板：非法模板回退默认（契约：template 非法值回退默认 business_blue）
        if not self.template_service.validate_template(template_id):
            template_id = self.template_service.get_default_template()

        template_path = self.template_service.get_template_path(template_id)
        if not template_path:
            raise BizException(3004, f"模板 {template_id} 不存在")

        # 输出目录：{PPT_OUTPUT_DIR}/{user_id}/{project_id}.pptx
        user_output_dir = self.output_dir / str(user_id)
        user_output_dir.mkdir(parents=True, exist_ok=True)
        output_path = user_output_dir / f"{project_id}.pptx"

        try:
            prs = Presentation(template_path)

            slides = outline.get("slides", [])
            for i, slide_data in enumerate(slides):
                if i >= len(prs.slides):
                    # 模板页面不够 → 按当前模板布局新建页
                    layout = self._get_best_layout(prs, template_id, slide_data["layout"])
                    slide = prs.slides.add_slide(layout)
                else:
                    slide = prs.slides[i]

                # 渲染页面内容（不同 layout 走不同渲染分支）
                self._render_slide(slide, slide_data, template_id)

                # 页码（右下角，10pt，灰色）
                self._add_page_number(prs, slide, i + 1)

            prs.save(str(output_path))
            return str(output_path)

        except BizException:
            raise
        except Exception as e:
            raise BizException(3005, f"PPT生成失败: {str(e)}")

    # ---------- 布局选择 ----------
    def _get_best_layout(self, prs: Presentation, template_id: str, layout_key: str):
        """按模板映射取布局；映射缺失或越界时回退标题布局"""
        layout_index = self.template_service.get_layout_index(template_id, layout_key)
        if layout_index is not None and 0 <= layout_index < len(prs.slide_layouts):
            return prs.slide_layouts[layout_index]
        return prs.slide_layouts[0]

    # ---------- 渲染分发 ----------
    def _render_slide(self, slide, slide_data: Dict, template_id: str):
        """按布局类型分发渲染"""
        layout_key = slide_data.get("layout", "content")
        content = slide_data.get("content", "")

        if layout_key == "title":
            self._render_title_slide(slide, content)
        elif layout_key == "contents":
            self._render_contents_slide(slide, content)
        elif layout_key == "two_content":
            self._render_two_content_slide(slide, content)
        elif layout_key == "end":
            self._render_end_slide(slide, content)
        else:
            self._render_content_slide(slide, content)

    # ---------- 各布局渲染 ----------
    def _render_title_slide(self, slide, content: str):
        """封面页：主标题 + 副标题"""
        lines = [l.strip() for l in content.split("\n") if l.strip()]

        if slide.shapes.title:
            title = slide.shapes.title
            title.text = lines[0] if lines else content
            self._format_shape(title, TITLE_FONT_SIZE, True, COLOR_TITLE, PP_ALIGN.CENTER)

        # 副标题占位符（idx=1）
        subtitle = self._get_placeholder(slide, idx=1)
        if subtitle and len(lines) > 1:
            subtitle.text = lines[1]
            self._format_shape(subtitle, 24, False, COLOR_BODY, PP_ALIGN.CENTER)

    def _render_contents_slide(self, slide, content: str):
        """目录页：标题 + 目录条目"""
        lines = [l.strip() for l in content.split("\n") if l.strip()]

        if slide.shapes.title:
            slide.shapes.title.text = "目录"
            self._format_shape(slide.shapes.title, TITLE_FONT_SIZE, True, COLOR_TITLE, PP_ALIGN.LEFT)

        body = self._get_body_placeholder(slide)
        if body:
            self._fill_lines(body, lines[:6], 20, False, COLOR_BODY)

    def _render_content_slide(self, slide, content: str):
        """内容页（单栏）：标题 + 要点正文"""
        lines = [l.strip() for l in content.split("\n") if l.strip()]

        if slide.shapes.title:
            slide.shapes.title.text = lines[0] if lines else "标题"
            self._format_shape(slide.shapes.title, TITLE_FONT_SIZE, True, COLOR_TITLE, PP_ALIGN.LEFT)

        body_lines = lines[1:] if len(lines) > 1 else lines
        body = self._get_body_placeholder(slide)
        if body:
            self._fill_lines(body, body_lines, BODY_FONT_SIZE, False, COLOR_BODY)

    def _render_two_content_slide(self, slide, content: str):
        """内容页（双栏）：标题 + 左/右两栏正文"""
        lines = [l.strip() for l in content.split("\n") if l.strip()]

        if slide.shapes.title:
            slide.shapes.title.text = lines[0] if lines else "标题"
            self._format_shape(slide.shapes.title, TITLE_FONT_SIZE, True, COLOR_TITLE, PP_ALIGN.LEFT)

        body_lines = lines[1:] if len(lines) > 1 else lines
        mid = len(body_lines) // 2
        left_lines, right_lines = body_lines[:mid], body_lines[mid:]

        left_box = self._get_placeholder(slide, idx=1)
        right_box = self._get_placeholder(slide, idx=2)

        if left_box:
            self._fill_lines(left_box, left_lines[:4], 16, False, COLOR_BODY)
        if right_box:
            self._fill_lines(right_box, right_lines[:4], 16, False, COLOR_BODY)

    def _render_end_slide(self, slide, content: str):
        """结束页：谢谢 + 落款"""
        if slide.shapes.title:
            slide.shapes.title.text = "谢谢"
            self._format_shape(slide.shapes.title, TITLE_FONT_SIZE, True, COLOR_TITLE, PP_ALIGN.CENTER)

        body = self._get_body_placeholder(slide)
        if body:
            body.text = content
            self._format_shape(body, 20, False, COLOR_BODY, PP_ALIGN.CENTER)

    # ---------- 文本填充与溢出处理 ----------
    def _fill_lines(self, shape, lines: List[str], font_size: int, bold: bool, color: RGBColor):
        """将多行文本填入占位符；溢出时缩减字号（最小 10pt），再溢出则截断 + 省略号"""
        if not lines:
            return

        tf = shape.text_frame
        tf.word_wrap = True
        # 清空默认段落，保留一个空段落作为第一行
        tf.clear()
        first_p = tf.paragraphs[0]

        # 估算最大可容纳行数（按 18pt 每行约 0.32 英寸，内容占位符高约 4.5 英寸）
        max_lines = 10
        overflow = len(lines) > max_lines

        # 溢出 → 缩减字号（按超出比例逐档下调，最小 10pt）
        if overflow:
            font_size = max(MIN_FONT_SIZE, int(font_size * (max_lines / len(lines))))

        shown = lines[:max_lines]
        for i, line in enumerate(shown):
            p = first_p if i == 0 else tf.add_paragraph()
            text = line
            # 仍溢出 → 最后一行截断 + 省略号
            if i == len(shown) - 1 and overflow:
                text = text[:18] + "…"
            p.text = text
            self._apply_paragraph(p, font_size, bold, color)

    # ---------- 页码 ----------
    def _add_page_number(self, prs, slide, page_num: int):
        """右下角页码，10pt 灰色 #999999"""
        width, height = prs.slide_width, prs.slide_height
        box = slide.shapes.add_textbox(
            Inches(0), Inches(0), Inches(1), Inches(0.4)
        )
        # 定位到右下角（水平右对齐到页宽 - 0.5 英寸，垂直靠底部）
        box.left = int(width * 0.93)
        box.top = int(height * 0.93)
        box.width = Inches(0.7)
        box.height = Inches(0.35)

        tf = box.text_frame
        tf.text = str(page_num)
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.RIGHT
        self._apply_font(p.runs[0], 10, False, COLOR_PAGE)

    # ---------- 占位符查找 ----------
    def _get_placeholder(self, slide, idx: int):
        """按占位符索引查找"""
        for shape in slide.shapes.placeholders:
            if shape.placeholder_format.idx == idx:
                return shape
        return None

    def _get_body_placeholder(self, slide):
        """查找正文占位符（非标题的第一个 body 占位符）"""
        for shape in slide.shapes.placeholders:
            if shape.placeholder_format.idx != 0:
                return shape
        return None

    # ---------- 字体/段落格式化 ----------
    def _format_shape(self, shape, font_size: int, bold: bool, color: RGBColor, align: PP_ALIGN):
        """格式化占位符全部段落"""
        tf = shape.text_frame
        for p in tf.paragraphs:
            p.alignment = align
            p.line_spacing = 1.5
            for run in p.runs:
                self._apply_font(run, font_size, bold, color)

    def _apply_paragraph(self, paragraph, font_size: int, bold: bool, color: RGBColor):
        """格式化单个段落（行距 1.5）"""
        paragraph.line_spacing = 1.5
        for run in paragraph.runs:
            self._apply_font(run, font_size, bold, color)

    def _apply_font(self, run, font_size: int, bold: bool, color: RGBColor):
        """设置 run 字体：中英文统一微软雅黑（latin/ea/cs 均设置，避免中文乱码）"""
        run.font.name = FONT_NAME
        run.font.size = Pt(font_size)
        run.font.bold = bold
        run.font.color.rgb = color

        # 东亚字体：python-pptx 无公开 API，直接操作底层 XML 设置 a:ea
        rPr = run._r.get_or_add_rPr()
        for tag in ("a:latin", "a:ea", "a:cs"):
            el = rPr.find(qn(tag))
            if el is None:
                el = rPr.makeelement(qn(tag), {})
                rPr.append(el)
            el.set("typeface", FONT_NAME)