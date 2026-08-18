"""PPT文件生成服务 - 使用python-pptx渲染PPT

职责：
1. 按 template_mapping.json 选母版布局填入文本（字体/字号/颜色/对齐）
2. 文本溢出处理：动态缩减字号（最小 10pt）→ 仍溢出则截断 + 省略号
3. 每页右下角渲染页码（10pt 灰色）
"""

import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional

import httpx
from loguru import logger
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from app.core.config import settings
from app.core.response import BizException
from app.services.ppt_template_service import PPTTemplateService

# ---------- 渲染配色（5.4 起改由模板配置 color_palette 驱动，FALLBACK_PALETTE 为回退色板） ----------
COLOR_PAGE = RGBColor(0x99, 0x99, 0x99)    # 页码灰（页码独立于主题配色）
# 字体与字号（G1 外置到 config.py，可通过 .env 覆盖；FONT_NAME 中英文均生效）
FONT_NAME = settings.FONT_NAME
MIN_FONT_SIZE = settings.MIN_FONT_SIZE        # 溢出缩减字号的下限
TITLE_FONT_SIZE = settings.TITLE_FONT_SIZE    # 标题字号（契约：32pt）
BODY_FONT_SIZE = settings.BODY_FONT_SIZE      # 正文字号（契约：18pt）
FALLBACK_PALETTE = {
    "primary": "1A3C6E",      # 主色：标题、重点色块
    "secondary": "2B5A9F",    # 辅色：小标题、副文字
    "accent": "4A90D9",       # 强调色：装饰色块、卡片边框
    "background": "F5F7FA",   # 背景色
    "surface": "FFFFFF",      # 卡片/表面色
    "text": "333333",         # 正文色
    "muted": "999999",        # 弱化文字（页码）
    "highlight": "C00000",    # 警告/重点
}

# 新布局 → 回退布局（模板不支持该布局时按此回退，见 5.7 §4.4）
_LAYOUT_FALLBACK = {
    "split": "content",
    "quote": "content",
    "data": "content",
    "profile": "two_content",
    "comparison": "two_content",
}

# 表格占位符索引（母版 Layout 1/3 的 sldNum，见 5.8 页码修正）
_PAGE_NUMBER_PH_IDX = 12

# emoji 图标映射（零依赖图标方案，5.6 §8）：主题关键词 → 图标
EMOJI_ICONS = {
    "安全": "⚠️", "禁止": "🚫", "警告": "❗", "成功": "✅",
    "定义": "📖", "统计": "📊", "防护": "🛡️", "案例": "📋",
}


def _clean_markdown(text: str) -> str:
    """清洗 LLM 输出中的 Markdown 标记（5.8 P0-1）。

    处理：**加粗**、行首 * / - bullet、行首 # 标题；
    保留：pipe 表格（| a | b |）与 --- 分隔线（comparison 布局依赖 "---" 分栏）。
    """
    if not text:
        return text
    # **加粗** → 保留文字
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    # 行首 * / - bullet → • 前缀（仅整行匹配，不破坏乘号等）
    text = re.sub(r"^\s*\*\s+", "• ", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*-\s+", "• ", text, flags=re.MULTILINE)
    # 行首 # 标题标记（最多 6 级）
    text = re.sub(r"^\s*#{1,6}\s+", "", text, flags=re.MULTILINE)
    # 清理多余空行，保留单一换行结构
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def _generate_cover_image(prompt: str, out_png: str, timeout: int = 120) -> str:
    """调用通义万相生成封面图（异步三段式：提交任务 → 轮询状态 → 下载图片）。

    依赖 settings.DASHSCOPE_API_KEY；失败时抛出 RuntimeError，由调用方降级处理。
    """
    key = settings.DASHSCOPE_API_KEY
    if not key:
        raise RuntimeError("DASHSCOPE_API_KEY 未配置，无法生成封面图")

    submit_url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis"
    task_url = "https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}"
    headers = {
        "Authorization": f"Bearer {key}",
        "X-DashScope-Async": "enable",
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=60) as client:
        # 1. 提交任务，获取 task_id
        resp = client.post(
            submit_url,
            headers=headers,
            json={
                "model": "wanx2.1-t2i-turbo",
                "input": {"prompt": prompt},
                "parameters": {"size": "1280*720", "n": 1},  # 16:9 封面比例
            },
        )
        resp.raise_for_status()
        task_id = resp.json()["output"]["task_id"]

        # 2. 轮询任务状态
        start = time.time()
        image_url = None
        while time.time() - start < timeout:
            r = client.get(
                task_url.format(task_id=task_id),
                headers={"Authorization": f"Bearer {key}"},
            )
            r.raise_for_status()
            task_status = r.json()["output"]["task_status"]
            if task_status == "SUCCEEDED":
                image_url = r.json()["output"]["results"][0]["url"]
                break
            if task_status in ("FAILED", "CANCELED", "INVALID_ARGS"):
                raise RuntimeError(f"文生图任务失败: {task_status}")
            time.sleep(settings.COVER_IMAGE_POLL_INTERVAL)  # 轮询间隔（G1 可配置，默认 2s）
        if image_url is None:
            raise RuntimeError(f"文生图超时（{timeout}秒）")

        # 3. 下载图片
        img_resp = client.get(image_url)
        img_resp.raise_for_status()
        with open(out_png, "wb") as f:
            f.write(img_resp.content)

    return out_png


def _render_chart_png(data: dict, out_png: str, title: str = "") -> Optional[str]:
    """把字典数据画成柱状图 PNG（供 add_picture 插入 PPT）。

    依赖 matplotlib（当前 requirements 未安装）；未安装时返回 None，调用方回退文本展示。
    """
    try:
        import matplotlib

        matplotlib.use("Agg")
        matplotlib.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "sans-serif"]
        matplotlib.rcParams["axes.unicode_minus"] = False
        import matplotlib.pyplot as plt
    except ImportError:
        logger.warning("matplotlib 未安装，跳过图表渲染，回退文本展示")
        return None

    labels = list(data.keys())
    values = list(data.values())

    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    ax.bar(labels, values, color="#2B5A9F")
    if title:
        ax.set_title(title, fontsize=16)
    ax.tick_params(labelsize=10)
    fig.tight_layout()
    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)
    return out_png


class PPTGenerator:
    """PPT文件生成器"""

    def __init__(self):
        self.template_service = PPTTemplateService()
        self.output_dir = Path(settings.PPT_OUTPUT_DIR)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        # 当前正在渲染的 Presentation（渲染方法按需读取页面尺寸），生成结束后置空
        self.prs: Presentation = None
        # 配色缓存：template_id → palette dict
        self._palette_cache: Dict[str, dict] = {}

    # ---------- 主入口 ----------
    def generate_ppt(
        self,
        project_id: int,
        user_id: int,
        outline: Dict,
        template_id: str = "business_blue"
    ) -> str:
        """按大纲渲染 PPT 文件，返回生成文件的绝对路径
        
        契约：template 非法值回退默认 business_blue
        输出目录结构：{PPT_OUTPUT_DIR}/{user_id}/{project_id}.pptx
        """
        # 验证模板：非法模板回退默认（契约：template 非法值回退默认 business_blue）
        if not self.template_service.validate_template(template_id):
            template_id = self.template_service.get_default_template()

        # 模板 .pptx 文件缺失时仅回退默认模板文件（template_id 保持不变，
        # 配色/布局仍按选中模板生效，如 safety_orange/tech_green 共用 business_blue 母版渲染）
        template_path = self.template_service.get_template_path(template_id)
        if not template_path:
            default_template = self.template_service.get_default_template()
            template_path = self.template_service.get_template_path(default_template)
            if not template_path:
                raise BizException(3004, f"默认模板 {default_template} 不存在")

        # 输出目录：{PPT_OUTPUT_DIR}/{user_id}/{project_id}.pptx
        user_output_dir = self.output_dir / str(user_id)
        user_output_dir.mkdir(parents=True, exist_ok=True)
        output_path = user_output_dir / f"{project_id}.pptx"

        try:
            prs = Presentation(template_path)
            # 保存实例引用：渲染方法需读取页面尺寸/母版信息（5.7 前置要求）
            self.prs = prs

            # 删除模板自带示例页：完整模板的示例页为文本框（非占位符），
            # 复用会导致内容无法填充；统一按布局新建页，背景/装饰由母版继承
            sldIdLst = prs.slides._sldIdLst
            for sldId in list(sldIdLst):
                rId = sldId.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
                prs.part.drop_rel(rId)
                sldIdLst.remove(sldId)

            slides = outline.get("slides", [])
            for i, slide_data in enumerate(slides):
                # 按当前模板布局新建页
                layout = self._get_best_layout(prs, template_id, slide_data["layout"])
                slide = prs.slides.add_slide(layout)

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
        finally:
            # 释放 Presentation 引用，避免长驻对象占用内存
            self.prs = None

    # ---------- 布局选择 ----------
    def _get_best_layout(self, prs: Presentation, template_id: str, layout_key: str):
        """按模板映射取布局；映射缺失/越界时按 _LAYOUT_FALLBACK 回退，再失败回退标题布局"""
        layout_index = self.template_service.get_layout_index(template_id, layout_key)
        if layout_index is not None and 0 <= layout_index < len(prs.slide_layouts):
            return prs.slide_layouts[layout_index]
        # 模板不支持该布局 → 尝试回退布局（如 split → content）
        fallback_key = _LAYOUT_FALLBACK.get(layout_key)
        if fallback_key:
            fallback_index = self.template_service.get_layout_index(template_id, fallback_key)
            if fallback_index is not None and 0 <= fallback_index < len(prs.slide_layouts):
                return prs.slide_layouts[fallback_index]
        return prs.slide_layouts[0]  # 最终回退标题布局

    # ---------- 配色 ----------
    def _get_palette(self, template_id: str) -> dict:
        """从模板配置读取配色方案；未配置或异常时回退硬编码色板（缓存结果）"""
        if template_id in self._palette_cache:
            return self._palette_cache[template_id]
        palette = self.template_service.get_color_palette(template_id)
        if not palette:
            palette = dict(FALLBACK_PALETTE)
        self._palette_cache[template_id] = palette
        return palette

    def _color(self, palette: dict, key: str) -> RGBColor:
        """从配色字典取色并转为 RGBColor（兼容带 "#" 的配置值）"""
        hex_str = palette.get(key, "333333").lstrip("#")
        return RGBColor.from_string(hex_str)

    # ---------- 5.6 通用视觉工具 ----------
    def _page_accent(self, palette: dict, slide_data: Dict) -> RGBColor:
        """页面级强调色：大纲含 accent_color 字段时优先使用，否则用模板 accent"""
        page_accent = slide_data.get("accent_color")
        if page_accent:
            try:
                return RGBColor.from_string(str(page_accent).lstrip("#"))
            except ValueError:
                pass
        return self._color(palette, "accent")

    def _set_slide_background(self, slide, palette: dict):
        """设置幻灯片背景色（flat 风格，取模板 background 令牌）"""
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = self._color(palette, "background")

    def _add_bottom_color_band(self, slide, palette: dict):
        """color_block 背景：页面底部加一条主题色色带（视觉收尾）"""
        band = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            Inches(0), self.prs.slide_height - Inches(0.3),
            self.prs.slide_width, Inches(0.3)
        )
        band.fill.solid()
        band.fill.fore_color.rgb = self._color(palette, "primary")
        band.line.fill.background()

    def _render_card(self, slide, x: float, y: float, w: float, h: float,
                     title: str, body: str, palette: dict, accent_color: RGBColor = None):
        """渲染「要点卡片」：圆角矩形 + 浅底色 + 加粗标题 + 正文（5.6 §4.1）"""
        card_shape = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(x), Inches(y), Inches(w), Inches(h)
        )
        card_shape.fill.solid()
        card_shape.fill.fore_color.rgb = self._color(palette, "surface")
        # 卡片描边用强调色（页面级 accent_color 或模板级 accent）
        accent = accent_color or self._color(palette, "accent")
        card_shape.line.color.rgb = accent
        card_shape.line.width = Pt(1.25)

        tf = card_shape.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.2)
        tf.margin_right = Inches(0.2)
        tf.margin_top = Inches(0.12)
        tf.margin_bottom = Inches(0.1)

        p = tf.paragraphs[0]
        run = p.add_run()
        run.text = title
        run.font.size = Pt(18)
        run.font.bold = True
        run.font.color.rgb = self._color(palette, "primary")

        # 正文行：卡片高度固定，不扩展高度，仅缩字号/截断（expand_height=False）
        body_lines = [l.strip() for l in (body or "").split("\n") if l.strip()]
        if body_lines:
            shown_body, fs_body, ls_body = self._fit_text(
                card_shape, body_lines, 14, line_spacing=1.3, expand_height=False
            )
            for line in shown_body:
                p2 = tf.add_paragraph()
                run2 = p2.add_run()
                run2.text = line
                run2.font.size = Pt(fs_body)
                run2.font.color.rgb = self._color(palette, "text")
                p2.line_spacing = ls_body

    def _match_icon(self, title: str):
        """根据标题关键词匹配 emoji 图标（5.6 §8），无匹配返回 None"""
        if not title:
            return None
        for keyword, icon in EMOJI_ICONS.items():
            if keyword in title:
                return icon
        return None

    def _render_icon_text(self, slide, x: float, y: float, icon: str, text: str, palette: dict):
        """在指定坐标插入 emoji 图标 + 文字（5.6 §8.1）"""
        combined = f"{icon}  {text}" if text else icon
        tx_box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(0.7), Inches(0.4))
        tf = tx_box.text_frame
        p = tf.paragraphs[0]
        run = p.add_run()
        run.text = combined
        run.font.size = Pt(18)
        run.font.color.rgb = self._color(palette, "primary")

    def _render_emphasis_cards(self, slide, points: List[str], palette: dict,
                               x: float = 0.5, w: float = 9.0,
                               start_top: float = 1.7, card_h: float = 0.85,
                               gap: float = 0.18):
        """将要点列表渲染为纵向堆叠的卡片（5.5 emphasis_points → 5.6 卡片渲染）。

        溢出处理：按页面高度计算可容纳卡片数，超出部分截断（底部保留 0.3 英寸边距）。
        """
        # 页面高度（英寸），用于计算可容纳卡片数
        page_height_in = (self.prs.slide_height / 12700.0 / 72.0) if self.prs else 7.5
        bottom_margin = 0.3
        max_cards = 0
        y = start_top
        while y + card_h <= page_height_in - bottom_margin:
            max_cards += 1
            y += card_h + gap
        if max_cards <= 0:
            max_cards = 1

        if len(points) > max_cards:
            logger.warning(
                "要点卡片数 {} 超过页面可容纳 {} 张，已截断: {}",
                len(points), max_cards, slide.name,
            )

        for i, point in enumerate(points[:max_cards]):
            y = start_top + i * (card_h + gap)
            self._render_card(slide, x, y, w, card_h, point, "", palette)

    def _add_title_divider(self, slide, palette: dict):
        """标题占位符下方画一条细分割线（secondary 颜色），分隔标题与正文（5.8 P1-3：间距加大到 0.35 英寸）"""
        title_shape = slide.shapes.title
        if not title_shape:
            # 兼容自绘标题（business_red 等模板无 idx0 标题占位符时 _ensure_title 自绘）
            for shape in slide.shapes:
                if shape.name == "TITLE_FALLBACK":
                    title_shape = shape
                    break
        if not title_shape:
            return
        top = title_shape.top + title_shape.height + Inches(0.35)
        line_width = int(self.prs.slide_width) - Inches(1.0)  # 左右各留 0.5 英寸边距
        line_shape = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0.5), top, line_width, Inches(0.02)
        )
        line_shape.fill.solid()
        line_shape.fill.fore_color.rgb = self._color(palette, "secondary")
        line_shape.line.fill.background()

    def _fill_lines_with_emphasis(self, shape, lines: List[str], palette: dict,
                                  font_size: int = 18, bullet: bool = False,
                                  color: RGBColor = None):
        """填充多行文本；识别【警告】/【重点】前缀并用 highlight 色加粗显示。

        溢出处理：统一走 _fit_text（缩字号 → 截断 + 省略号）。
        """
        tf = shape.text_frame
        tf.word_wrap = True
        tf.clear()

        raw_lines = [l.strip() for l in lines if l.strip()]
        if not raw_lines:
            return
        if bullet:
            raw_lines = ["• " + l for l in raw_lines]

        shown_lines, final_font_size, line_spacing = self._fit_text(
            shape, raw_lines, font_size, line_spacing=1.5
        )

        for i, line in enumerate(shown_lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.line_spacing = line_spacing

            if line.startswith("【警告】") or line.startswith("【重点】"):
                run = p.add_run()
                run.text = line
                run.font.size = Pt(final_font_size)
                run.font.bold = True
                run.font.color.rgb = self._color(palette, "highlight")
            else:
                run = p.add_run()
                run.text = line
                run.font.size = Pt(final_font_size)
                run.font.color.rgb = color or self._color(palette, "text")

    def _insert_image_placeholder(self, slide, image_position: str, palette: dict):
        """图片降级占位框：浅色矩形 + 提示文字"""
        slide_width = self.prs.slide_width
        if image_position == "full":
            left, width = 0, int(slide_width)
        elif image_position == "left":
            left, width = 0, int(slide_width * 0.35)
        else:  # right / 默认
            left, width = int(slide_width * 0.65), int(slide_width * 0.35)

        # left/top/width/height 直接传 EMU 整数值（勿用 Inches() 二次换算）
        placeholder = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            left, Inches(0), width, self.prs.slide_height
        )
        placeholder.fill.solid()
        placeholder.fill.fore_color.rgb = self._color(palette, "background")
        placeholder.line.color.rgb = self._color(palette, "muted")
        placeholder.line.width = Pt(1)
        tf = placeholder.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        run = p.add_run()
        run.text = "此处可插入封面图"
        run.font.size = Pt(14)
        run.font.color.rgb = self._color(palette, "muted")

    def _insert_cover_image(self, slide, slide_data: Dict, palette: dict):
        """根据 image_position 插入封面图（通义万相文生图）；失败降级为占位框"""
        image_prompt = slide_data.get("image_prompt", "")
        image_position = slide_data.get("image_position", "none")
        if not image_prompt or image_position == "none":
            return

        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp_path = tmp.name
            _generate_cover_image(image_prompt, tmp_path)

            slide_width, slide_height = self.prs.slide_width, self.prs.slide_height
            if image_position == "full":
                pic = slide.shapes.add_picture(tmp_path, Inches(0), Inches(0), slide_width, slide_height)
                # 全屏封面图作为背景置底，避免盖住标题/副标题/色块/品牌条
                self._move_to_back(pic)
            elif image_position == "left":
                slide.shapes.add_picture(
                    tmp_path, Inches(0), Inches(0),
                    int(slide_width * 0.35), slide_height
                )
            else:  # right / 默认：右侧 35% 区域
                slide.shapes.add_picture(
                    tmp_path, int(slide_width * 0.65), Inches(0),
                    int(slide_width * 0.35), slide_height
                )
        except Exception as e:
            logger.warning("封面图生成失败，降级为占位框: {}", e)
            self._insert_image_placeholder(slide, image_position, palette)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

    # ---------- 占位符统一重排（本地渲染质量优化） ----------
    # 各布局的标准占位符位置（英寸，页面 13.33x7.5）。
    # 空壳模板（business_blue/safety_orange/tech_green，0 页无版式）的占位符位置不合理：
    # 标题仅 9 英寸宽（页面 13.3）、目录页标题在页面底部、内容区右侧大片空白、封面标题与
    # 右侧色块重叠。渲染代码不再依赖模板占位符原始位置，统一重排到与自绘装饰（背景色/
    # 分割线/右侧色块/品牌条）协调的标准位置，保证所有模板渲染效果一致。
    _LAYOUT_PLACEHOLDER_RECTS = {
        # 封面：标题/副标题收窄到左侧 65% 区域（右侧 8.7" 起为色块），避免重叠
        "title": {0: (0.5, 2.0, 7.5, 1.5), 1: (0.5, 3.8, 7.5, 2.0)},
        # 目录：标题移到顶部，正文全页宽（标题底 1.4 + 分割线 0.35 + 间距 0.2）
        "contents": {0: (0.5, 0.4, 12.3, 1.0), 1: (0.5, 1.95, 12.3, 5.0)},
        # 单栏：标题/正文全页宽
        "content": {0: (0.5, 0.4, 12.3, 1.0), 1: (0.5, 1.95, 12.3, 5.0)},
        # 双栏：两栏铺满全页宽
        "two_content": {0: (0.5, 0.4, 12.3, 1.0), 1: (0.5, 1.95, 6.0, 5.0), 2: (6.8, 1.95, 6.0, 5.0)},
        # 结束页：标题/正文居中偏上
        "end": {0: (0.5, 2.5, 12.3, 1.5), 1: (0.5, 4.2, 12.3, 2.0)},
        # 图文分栏：仅重排标题（正文由 _render_split_slide 按文字侧区域重排）
        "split": {0: (0.5, 0.4, 12.3, 1.0)},
        # 金句/数据：标题/正文全页宽
        "quote": {0: (0.5, 0.4, 12.3, 1.0), 1: (0.5, 1.95, 12.3, 5.0)},
        "data": {0: (0.5, 0.4, 12.3, 1.0), 1: (0.5, 1.95, 12.3, 5.0)},
        # 人物/对比：代码自绘，仅重排标题
        "profile": {0: (0.5, 0.4, 12.3, 1.0)},
        "comparison": {0: (0.5, 0.4, 12.3, 1.0)},
    }

    def _reposition_placeholders(self, slide, layout_key: str):
        """按布局类型统一重排占位符位置，适配 13.33x7.5 页面与自绘装饰。

        空壳模板占位符位置不合理（标题窄/目录标题在底部/内容区右侧空白），
        完整模板位置合理但统一重排后效果一致，避免依赖模板布局。
        """
        rects = self._LAYOUT_PLACEHOLDER_RECTS.get(layout_key)
        if not rects:
            return
        for idx, (l, t, w, h) in rects.items():
            ph = self._get_placeholder(slide, idx)
            if ph is not None:
                ph.left = int(Inches(l))
                ph.top = int(Inches(t))
                ph.width = int(Inches(w))
                ph.height = int(Inches(h))

    def _move_to_back(self, shape):
        """将形状移到最底层（z-order 最底），用于全屏封面图作为背景，避免盖住标题文字"""
        sp = shape._element
        spTree = sp.getparent()
        spTree.remove(sp)
        # spTree 结构: nvGrpSpPr(0), grpSpPr(1), 之后才是图形元素 → 插入 index 2 即最底层
        spTree.insert(2, sp)

    # ---------- 渲染分发 ----------
    def _render_slide(self, slide, slide_data: Dict, template_id: str):
        """按布局类型分发渲染（5.7 扩展为 10 种布局；未知布局回退 content）"""
        layout_key = slide_data.get("layout", "content")
        palette = self._get_palette(template_id)

        # 统一重排占位符位置（本地渲染质量优化：不依赖模板布局）
        self._reposition_placeholders(slide, layout_key)

        # 统一清洗 LLM 输出残留的 Markdown 标记（5.8 P0-1）
        # 大纲与逐页生成的内容都可能带 ** /* 等标记，在渲染入口收口清洗，覆盖所有来源
        slide_data = {**slide_data, "content": _clean_markdown(slide_data.get("content", ""))}

        # 页面级背景色（模板母版若未定义背景时保证非纯白底）
        background_style = slide_data.get("background_style", "flat")
        if background_style == "color_block":
            # color_block 背景：平铺底色 + 底部主题色带
            self._set_slide_background(slide, palette)
            self._add_bottom_color_band(slide, palette)
        else:
            # flat / gradient（gradient 暂未实现，按 flat 处理）
            self._set_slide_background(slide, palette)

        if layout_key == "title":
            self._render_title_slide(slide, slide_data, palette)
        elif layout_key == "contents":
            self._render_contents_slide(slide, slide_data, palette)
        elif layout_key == "content":
            self._render_content_slide(slide, slide_data, palette)
        elif layout_key == "two_content":
            self._render_two_content_slide(slide, slide_data, palette)
        elif layout_key == "end":
            self._render_end_slide(slide, slide_data, palette)
        elif layout_key == "split":
            self._render_split_slide(slide, slide_data, palette)
        elif layout_key == "quote":
            self._render_quote_slide(slide, slide_data, palette)
        elif layout_key == "data":
            self._render_data_slide(slide, slide_data, palette)
        elif layout_key == "profile":
            self._render_profile_slide(slide, slide_data, palette)
        elif layout_key == "comparison":
            self._render_comparison_slide(slide, slide_data, palette)
        else:
            self._render_content_slide(slide, slide_data, palette)  # 未知布局回退

    # ---------- 各布局渲染 ----------
    def _render_title_slide(self, slide, slide_data: Dict, palette: dict):
        """封面页：主标题 + 副标题 + 右侧大色块 + 左侧品牌条 + 封面图（若有）"""
        content = slide_data.get("content", "")
        lines = [l.strip() for l in content.split("\n") if l.strip()]

        title = self._ensure_title(slide, palette)
        title.text = lines[0] if lines else content
        self._format_shape(title, TITLE_FONT_SIZE, True, self._color(palette, "primary"), PP_ALIGN.LEFT)

        # 副标题占位符（idx=1）：多行/超长时走 _fit_text 缩字号/截断
        subtitle = self._get_placeholder(slide, idx=1)
        if subtitle and len(lines) > 1:
            sub_lines = lines[1:]
            shown_sub, fs_sub, ls_sub = self._fit_text(
                subtitle, sub_lines, 24, line_spacing=1.3
            )
            tf_sub = subtitle.text_frame
            tf_sub.clear()
            for i, line in enumerate(shown_sub):
                p_sub = tf_sub.paragraphs[0] if i == 0 else tf_sub.add_paragraph()
                p_sub.alignment = PP_ALIGN.LEFT
                p_sub.line_spacing = ls_sub
                run_sub = p_sub.add_run()
                run_sub.text = line
                self._apply_font(run_sub, fs_sub, False, self._color(palette, "text"))

        # 右侧大色块（accent 颜色，占右侧 35% 宽度）
        slide_width = self.prs.slide_width
        slide_height = self.prs.slide_height
        block = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            int(slide_width * 0.65), Inches(0),
            int(slide_width * 0.35), slide_height
        )
        block.fill.solid()
        block.fill.fore_color.rgb = self._color(palette, "accent")
        block.line.fill.background()

        # 左侧品牌条（primary 颜色，竖条，宽度 G1 可配置）
        brand_bar = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            Inches(0), Inches(0),
            Inches(settings.BRAND_BAR_WIDTH), slide_height
        )
        brand_bar.fill.solid()
        brand_bar.fill.fore_color.rgb = self._color(palette, "primary")
        brand_bar.line.fill.background()

        # 封面图（若有 image_prompt 与 image_position）
        image_prompt = slide_data.get("image_prompt")
        image_position = slide_data.get("image_position", "none")
        if image_prompt and image_position != "none":
            self._insert_cover_image(slide, slide_data, palette)
        elif slide_data.get("image_placeholder"):
            # 无文生图但要求占位框（供前端替换）时，插入空白占位框
            pos = image_position if image_position != "none" else "right"
            self._insert_image_placeholder(slide, pos, palette)

    def _render_contents_slide(self, slide, slide_data: Dict, palette: dict):
        """目录页：标题 + 分割线 + 目录条目"""
        content = slide_data.get("content", "")
        lines = [l.strip() for l in content.split("\n") if l.strip()]

        title = self._ensure_title(slide, palette)
        title.text = "目录"
        self._format_shape(title, TITLE_FONT_SIZE, True, self._color(palette, "primary"), PP_ALIGN.LEFT)

        self._add_title_divider(slide, palette)

        body = self._ensure_body(slide)
        if body:
            self._fill_lines(body, lines[:6], 20, False, self._color(palette, "text"))

    def _render_content_slide(self, slide, slide_data: Dict, palette: dict):
        """内容页（单栏）：标题 + 分割线 + 板块化正文或要点卡片（5.8 板块化 + 5.5 emphasis_points 卡片渲染）"""
        content = slide_data.get("content", "")
        emphasis_points = slide_data.get("emphasis_points")
        raw_lines = content.split("\n")
        lines = [l.strip() for l in raw_lines if l.strip()]

        # 标题优先取大纲 title 字段；兼容旧大纲（无 title）时回退 content 首行
        title_text = slide_data.get("title") or (lines[0] if lines else "标题")
        body_raw = raw_lines if slide_data.get("title") else (raw_lines[1:] if len(lines) > 1 else raw_lines)

        title = self._ensure_title(slide, palette)
        title.text = title_text
        self._format_shape(title, TITLE_FONT_SIZE, True, self._color(palette, "primary"), PP_ALIGN.LEFT)

        # 标题左侧 emoji 图标（5.6 §8：按标题关键词匹配，无匹配则跳过）
        icon = self._match_icon(title_text)
        if icon:
            self._render_icon_text(slide, 0.15, 0.35, icon, "", palette)

        self._add_title_divider(slide, palette)

        # emphasis_points 存在 → 优先卡片渲染要点（5.5 §2.1 + 5.6 §4.1）
        if emphasis_points:
            self._render_emphasis_cards(slide, emphasis_points, palette, start_top=2.0)
            return

        # 无 emphasis_points → 板块化正文（5.8 P0-2 pipe 表格 + P1-4 板块化）
        table_cells, rest_raw = self._extract_pipe_table(body_raw)
        body = self._ensure_body(slide)
        if body:
            if table_cells:
                self._render_pipe_table(slide, table_cells, palette)
                # 表格占据正文区，正文占位符下移至表格下方（表头 1.85 + 行高*行数 + 间距）
                body.top = int(Inches(1.85) + Inches(0.42 * min(len(table_cells), 6)) + Inches(0.25))
            else:
                # 无表格：正文从标题下方 0.55 英寸开始，增加呼吸空间（5.8 P1-3）
                title_shape = slide.shapes.title
                if title_shape:
                    body.top = int(title_shape.top + title_shape.height + Inches(0.55))
            sections = [s.strip() for s in "\n".join(rest_raw).split("\n\n") if s.strip()]
            if sections:
                self._fill_sections(body, sections, palette)

    def _extract_pipe_table(self, lines: List[str]):
        """识别 Markdown pipe 表格块（连续以 | 开头结尾的行）。

        返回 (表格单元格二维数组, 剔除表格后的剩余行)；不足 2 行数据视为无表格。
        """
        table = []
        rest = []
        in_table = False
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line.startswith("|") and line.endswith("|") and line.count("|") >= 2:
                cells = [c.strip() for c in line.strip("|").split("|")]
                # 对齐分隔行 |---|---| → 跳过
                if all(c.replace("-", "").replace(":", "") == "" for c in cells):
                    i += 1
                    in_table = True
                    continue
                if len(cells) >= 2:
                    table.append(cells)
                    in_table = True
                    i += 1
                    continue
            if in_table:
                break  # 表格块结束
            rest.append(lines[i])
            i += 1
        rest.extend(lines[i:])
        return (table if len(table) >= 2 else []), rest

    def _render_pipe_table(self, slide, cells: List[List[str]], palette: dict, top=None):
        """渲染 Markdown pipe 表格为真 PPT 表格：表头 primary 底白字 + 偶数行浅底纹（5.8 P0-2）。

        溢出处理：
        1. 单元格长文本限制长度（默认 40 字符，超出截断 + 省略号），避免撑爆行高
        2. 按各列内容最大长度分配列宽（长内容列更宽），避免窄列换行过多
        """
        rows = min(len(cells), 6)
        cols = max(len(r) for r in cells)
        if top is None:
            top = Inches(1.85)
        left = Inches(0.5)
        width = int(self.prs.slide_width) - Inches(1.0)
        gfx = slide.shapes.add_table(rows, cols, left, top, width, Inches(0.42 * rows))
        table = gfx.table
        # 关闭主题样式自带的表头/斑马纹，避免覆盖自定义填充
        try:
            table.first_row = False
            table.horz_banding = False
        except Exception:
            pass

        # 单元格文本限长（含表头），超出截断 + 省略号
        MAX_CELL_CHARS = 40
        truncated = []
        for r in range(rows):
            row_cells = []
            for c in range(cols):
                raw = cells[r][c] if c < len(cells[r]) else ""
                raw = raw.replace("\n", " ").strip()
                if len(raw) > MAX_CELL_CHARS:
                    raw = raw[:MAX_CELL_CHARS] + "…"
                row_cells.append(raw)
            truncated.append(row_cells)

        # 按内容长度分配列宽：每列取该列最大字符数，按比例分配总宽
        col_max_chars = [0] * cols
        for r in range(rows):
            for c in range(cols):
                col_max_chars[c] = max(col_max_chars[c], len(truncated[r][c]))
        total_chars = max(1, sum(col_max_chars))
        for c in range(cols):
            ratio = col_max_chars[c] / total_chars
            table.columns[c].width = int(width * ratio)

        for r in range(rows):
            for c in range(cols):
                cell = table.cell(r, c)
                cell.text = truncated[r][c]
                for paragraph in cell.text_frame.paragraphs:
                    paragraph.alignment = PP_ALIGN.CENTER if r == 0 else PP_ALIGN.LEFT
                    for run in paragraph.runs:
                        if r == 0:
                            self._apply_font(run, 14, True, RGBColor(0xFF, 0xFF, 0xFF))
                        else:
                            self._apply_font(run, 13, False, self._color(palette, "text"))
                if r == 0:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = self._color(palette, "primary")
                elif r % 2 == 0:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = self._color(palette, "background")

    def _fill_sections(self, shape, sections: List[str], palette: dict, font_size: int = BODY_FONT_SIZE):
        """板块化文本填充（5.8 P1-4）。

        每个板块（按空行分割）若含多行，首行视为板块标题：加粗 + primary 色；
        其余行按正文处理，识别【警告】/【重点】高亮。
        溢出处理：统一走 _fit_text（缩字号 → 截断 + 省略号）。
        """
        tf = shape.text_frame
        tf.word_wrap = True
        tf.clear()
        first = tf.paragraphs[0]

        # 展平为 (文本, 是否板块标题) 列表
        flat = []
        for section in sections:
            slines = [l.strip() for l in section.split("\n") if l.strip()]
            if not slines:
                continue
            for li, line in enumerate(slines):
                flat.append((line, len(slines) > 1 and li == 0))

        if not flat:
            return

        lines = [f[0] for f in flat]
        shown_lines, final_font_size, line_spacing = self._fit_text(
            shape, lines, font_size, line_spacing=1.4
        )

        for i, line in enumerate(shown_lines):
            p = first if i == 0 else tf.add_paragraph()
            p.line_spacing = line_spacing
            run = p.add_run()
            run.text = line
            is_title = flat[i][1] if i < len(flat) else False
            if is_title:
                # 板块标题：加粗 + primary 色
                self._apply_font(run, final_font_size + 2, True, self._color(palette, "primary"))
            elif line.startswith("【警告】") or line.startswith("【重点】"):
                self._apply_font(run, final_font_size, True, self._color(palette, "highlight"))
            else:
                self._apply_font(run, final_font_size, False, self._color(palette, "text"))

    def _render_two_content_slide(self, slide, slide_data: Dict, palette: dict):
        """内容页（双栏）：标题 + 分割线 + 左/右两栏正文（识别【警告】/【重点】高亮）"""
        content = slide_data.get("content", "")
        lines = [l.strip() for l in content.split("\n") if l.strip()]

        # 标题优先取大纲 title 字段；兼容旧大纲（无 title）时回退 content 首行
        title_text = slide_data.get("title") or (lines[0] if lines else "标题")
        body_lines = lines if slide_data.get("title") else (lines[1:] if len(lines) > 1 else lines)

        title = self._ensure_title(slide, palette)
        title.text = title_text
        self._format_shape(title, TITLE_FONT_SIZE, True, self._color(palette, "primary"), PP_ALIGN.LEFT)

        self._add_title_divider(slide, palette)

        mid = len(body_lines) // 2
        left_lines, right_lines = body_lines[:mid], body_lines[mid:]

        left_box = self._get_placeholder(slide, idx=1)
        right_box = self._get_placeholder(slide, idx=2)
        if left_box is None:
            left_box = self._ensure_body(slide, top=1.95, height=5.0, left=0.5, width=6.0)
        if right_box is None:
            right_box = self._ensure_body(slide, top=1.95, height=5.0, left=6.8, width=6.0)

        if left_box:
            self._fill_lines_with_emphasis(left_box, left_lines[:4], palette, 16)
        if right_box:
            self._fill_lines_with_emphasis(right_box, right_lines[:4], palette, 16)

    def _render_end_slide(self, slide, slide_data: Dict, palette: dict):
        """结束页：谢谢 + 落款"""
        content = slide_data.get("content", "")
        title = self._ensure_title(slide, palette)
        title.text = "谢谢"
        self._format_shape(title, TITLE_FONT_SIZE, True, self._color(palette, "primary"), PP_ALIGN.CENTER)

        body = self._ensure_body(slide, top=4.2, height=2.0)
        body.text = content
        self._format_shape(body, 20, False, self._color(palette, "text"), PP_ALIGN.CENTER)

        # 删除结束页多余占位符（end 布局映射到 Comparison 母版，idx>=2 占位符残留空框）
        for idx in range(2, 6):
            extra = self._get_placeholder(slide, idx)
            if extra is not None:
                extra._element.getparent().remove(extra._element)

    # ---------- 新布局渲染（5.7：split / quote / data / profile / comparison） ----------
    def _render_split_slide(self, slide, slide_data: Dict, palette: dict):
        """split 布局：图文分栏（默认左文右图，image_position="left" 则左图右文）"""
        content = slide_data.get("content", "")
        image_position = slide_data.get("image_position", "right")
        emphasis_points = slide_data.get("emphasis_points")

        # 1. 标题 + 分割线
        title = self._ensure_title(slide, palette)
        title.text = slide_data.get("title", "标题")
        self._format_shape(title, 32, True, self._color(palette, "primary"), PP_ALIGN.LEFT)

        self._add_title_divider(slide, palette)

        # 2. 图片侧 vs 文字侧（按页面宽度比例分配区域，统一用 EMU 整数值）
        slide_width = self.prs.slide_width
        if image_position == "left":
            # 左图右文：右侧为文字区
            text_left = int(slide_width * 0.42)
            text_width = int(slide_width * 0.55)
        else:
            # 左文右图（默认）：左侧为文字区
            text_left = int(Inches(0.3))
            text_width = int(slide_width * 0.55)

        body_shape = self._get_body_placeholder(slide)
        if body_shape:
            # 已有正文占位符时收窄到文字侧区域，避免与另一侧配图重叠
            body_shape.left = text_left
            body_shape.width = text_width
        else:
            body_shape = slide.shapes.add_textbox(
                text_left, Inches(1.5), text_width, Inches(5.0)
            )

        # 3. 文字区填充：优先要点列表，否则普通文本（识别【警告】/【重点】高亮）
        if emphasis_points:
            self._fill_lines_with_emphasis(body_shape, emphasis_points, palette, 16)
        else:
            lines = [l.strip() for l in content.split("\n") if l.strip()]
            self._fill_lines_with_emphasis(body_shape, lines, palette, BODY_FONT_SIZE)

        # 4. 配图区：5.6 起尝试真实文生图，失败降级占位框；无提示词但要求占位框时直接占位
        image_prompt = slide_data.get("image_prompt")
        if image_prompt and image_position != "none":
            self._insert_split_image(slide, image_position, palette, slide_data)
        elif slide_data.get("image_placeholder") and image_position != "none":
            self._insert_split_image(slide, image_position, palette, {})

    def _render_quote_slide(self, slide, slide_data: Dict, palette: dict):
        """quote 布局：大字号金句 + 左侧大引号装饰"""
        content = slide_data.get("content", "")

        # 1. 标题
        title = self._ensure_title(slide, palette)
        title.text = slide_data.get("title", "金句")
        self._format_shape(title, 24, True, self._color(palette, "secondary"), PP_ALIGN.LEFT)

        # 2. 金句正文（28pt、secondary、斜体、左对齐）；多行/超长走 _fit_text 缩字号
        body = self._ensure_body(slide)
        if body:
            lines = [l.strip() for l in content.split("\n") if l.strip()]
            shown_lines, fs, ls = self._fit_text(body, lines, 28, line_spacing=1.3)
            for i, line in enumerate(shown_lines):
                p = body.text_frame.paragraphs[0] if i == 0 else body.text_frame.add_paragraph()
                run = p.add_run()
                run.text = line
                run.font.size = Pt(fs)
                run.font.color.rgb = self._color(palette, "secondary")
                run.font.italic = True
                p.line_spacing = ls

        # 3. 左侧大引号装饰
        quote_mark = slide.shapes.add_textbox(Inches(0.3), Inches(1.2), Inches(1.2), Inches(1.2))
        tf = quote_mark.text_frame
        run = tf.paragraphs[0].add_run()
        run.text = "\u201C"  # 左双引号
        run.font.size = Pt(120)
        run.font.color.rgb = self._color(palette, "accent")
        run.font.bold = True

    def _render_data_slide(self, slide, slide_data: Dict, palette: dict):
        """data 布局：JSON 数据 → matplotlib 图表（未安装/格式不符时回退「大数字 + 说明」）"""
        content = slide_data.get("content", "")
        slide_title = slide_data.get("title", "数据")

        # 1. 标题
        title = self._ensure_title(slide, palette)
        title.text = slide_title
        self._format_shape(title, 32, True, self._color(palette, "primary"), PP_ALIGN.LEFT)

        self._add_title_divider(slide, palette)

        # 2. 尝试将 content 中的 JSON 对象渲染为柱状图（5.6 §7.2）
        chart_drawn = self._try_render_chart(slide, content, slide_title)
        if chart_drawn:
            return

        # 3. 回退：「大数字 + 说明」格式（第一行为数字）
        lines = [l.strip() for l in content.split("\n") if l.strip()]
        if len(lines) >= 2 and lines[0].isdigit():
            big_number = lines[0]
            description = "\n".join(lines[1:])

            num_box = slide.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(9), Inches(1.5))
            tf = num_box.text_frame
            p = tf.paragraphs[0]
            run = p.add_run()
            run.text = big_number
            run.font.size = Pt(48)
            run.font.bold = True
            run.font.color.rgb = self._page_accent(palette, slide_data)
            p.alignment = PP_ALIGN.CENTER

            desc_box = slide.shapes.add_textbox(Inches(0.5), Inches(3.0), Inches(9), Inches(2))
            tf2 = desc_box.text_frame
            tf2.word_wrap = True
            desc_lines = [l.strip() for l in description.split("\n") if l.strip()]
            shown_desc, fs_desc, ls_desc = self._fit_text(
                desc_box, desc_lines, 18, line_spacing=1.3
            )
            for i, line in enumerate(shown_desc):
                p2 = tf2.paragraphs[0] if i == 0 else tf2.add_paragraph()
                run2 = p2.add_run()
                run2.text = line
                run2.font.size = Pt(fs_desc)
                run2.font.color.rgb = self._color(palette, "text")
                p2.alignment = PP_ALIGN.CENTER
                p2.line_spacing = ls_desc
        else:
            # 最终回退普通内容页
            body = self._ensure_body(slide)
            if body:
                self._fill_lines(body, lines, BODY_FONT_SIZE, False, self._color(palette, "text"))

    def _try_render_chart(self, slide, content: str, slide_title: str) -> bool:
        """从 content 中提取 JSON 对象并渲染为柱状图；成功返回 True"""
        tmp_path = None
        try:
            match = re.search(r'\{[^{}]*"[^"]+"\s*:\s*[0-9.]+[^{}]*\}', content)
            if not match:
                return False
            chart_data = json.loads(match.group(0))
            if not isinstance(chart_data, dict):
                return False
            # 仅当所有 value 都是数字时才视为图表数据，避免误匹配 {"status": 200, ...} 等非图表 JSON
            if not chart_data or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool)
                for v in chart_data.values()
            ):
                return False

            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp_path = tmp.name
            chart_png = _render_chart_png(chart_data, tmp_path, title=slide_title)
            if not chart_png:
                return False

            slide.shapes.add_picture(chart_png, Inches(1.2), Inches(1.6), Inches(10.0), Inches(5.0))
            return True
        except Exception as e:
            logger.warning("图表渲染失败，回退文本展示: {}", e)
            return False
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

    def _render_profile_slide(self, slide, slide_data: Dict, palette: dict):
        """profile 布局：左侧圆形头像占位 + 右侧姓名/职位/简介"""
        content = slide_data.get("content", "")
        lines = [l.strip() for l in content.split("\n") if l.strip()]
        name = lines[0] if lines else ""
        position = lines[1] if len(lines) > 1 else ""
        bio = "\n".join(lines[2:]) if len(lines) > 2 else ""

        # 1. 左侧圆形头像占位（姓名首字）
        avatar = slide.shapes.add_shape(
            MSO_SHAPE.OVAL,
            Inches(0.5), Inches(1.0), Inches(2.0), Inches(2.0)
        )
        avatar.fill.solid()
        avatar.fill.fore_color.rgb = self._color(palette, "surface")
        avatar.line.color.rgb = self._color(palette, "primary")
        avatar.line.width = Pt(2)
        tf = avatar.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        run = p.add_run()
        run.text = name[0] if name else "?"
        run.font.size = Pt(36)
        run.font.bold = True
        run.font.color.rgb = self._color(palette, "primary")

        # 2. 右侧姓名 + 职位 + 简介
        text_left = Inches(2.8)
        text_width = Inches(6.5)

        name_box = slide.shapes.add_textbox(text_left, Inches(1.0), text_width, Inches(0.6))
        p_name = name_box.text_frame.paragraphs[0]
        run_name = p_name.add_run()
        run_name.text = name
        run_name.font.size = Pt(28)
        run_name.font.bold = True
        run_name.font.color.rgb = self._color(palette, "primary")

        if position:
            pos_box = slide.shapes.add_textbox(text_left, Inches(1.6), text_width, Inches(0.5))
            p_pos = pos_box.text_frame.paragraphs[0]
            run_pos = p_pos.add_run()
            run_pos.text = position
            run_pos.font.size = Pt(20)
            run_pos.font.color.rgb = self._color(palette, "secondary")

        if bio:
            bio_box = slide.shapes.add_textbox(text_left, Inches(2.2), text_width, Inches(3))
            tf_bio = bio_box.text_frame
            tf_bio.word_wrap = True
            bio_lines = [l.strip() for l in bio.split("\n") if l.strip()]
            shown_bio, fs_bio, ls_bio = self._fit_text(
                bio_box, bio_lines, 16, line_spacing=1.4
            )
            for i, line in enumerate(shown_bio):
                p_bio = tf_bio.paragraphs[0] if i == 0 else tf_bio.add_paragraph()
                run_bio = p_bio.add_run()
                run_bio.text = line
                run_bio.font.size = Pt(fs_bio)
                run_bio.font.color.rgb = self._color(palette, "text")
                p_bio.line_spacing = ls_bio

    def _render_comparison_slide(self, slide, slide_data: Dict, palette: dict):
        """comparison 布局：左右两个圆角矩形色块对比（content 用 --- 分隔左右）"""
        content = slide_data.get("content", "")

        # 按 "---" 分隔左右两部分
        parts = content.split("---")
        left_side = parts[0].strip() if len(parts) > 0 else ""
        right_side = parts[1].strip() if len(parts) > 1 else ""
        left_lines = [l.strip() for l in left_side.split("\n") if l.strip()]
        right_lines = [l.strip() for l in right_side.split("\n") if l.strip()]

        slide_width = self.prs.slide_width
        half_width = int(slide_width * 0.45)
        gap = int(slide_width * 0.1)
        left = int(Inches(0.3))  # 左侧起点（EMU）

        # 1. 左侧色块（primary 描边）
        left_block = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            left, Inches(1.0),
            half_width, Inches(5.0)
        )
        left_block.fill.solid()
        left_block.fill.fore_color.rgb = self._color(palette, "surface")
        left_block.line.color.rgb = self._color(palette, "primary")
        left_block.line.width = Pt(2)

        if left_lines:
            tf_left = left_block.text_frame
            tf_left.word_wrap = True
            tf_left.margin_left = Inches(0.2)
            tf_left.margin_right = Inches(0.2)
            tf_left.margin_top = Inches(0.2)
            # 色块高度固定，不扩展高度：全部行走 _fit_text 缩字号/截断
            shown_left, fs_left, ls_left = self._fit_text(
                left_block, left_lines, 16, line_spacing=1.3, expand_height=False
            )
            for i, line in enumerate(shown_left):
                p = tf_left.paragraphs[0] if i == 0 else tf_left.add_paragraph()
                run = p.add_run()
                run.text = line
                if i == 0:
                    run.font.size = Pt(fs_left)
                    run.font.bold = True
                    run.font.color.rgb = self._color(palette, "primary")
                else:
                    run.font.size = Pt(fs_left)
                    run.font.color.rgb = self._color(palette, "text")
                p.line_spacing = ls_left

        # 2. 右侧色块（accent 描边）
        right_block = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            left + half_width + gap, Inches(1.0),
            half_width, Inches(5.0)
        )
        right_block.fill.solid()
        right_block.fill.fore_color.rgb = self._color(palette, "surface")
        right_block.line.color.rgb = self._color(palette, "accent")
        right_block.line.width = Pt(2)

        if right_lines:
            tf_right = right_block.text_frame
            tf_right.word_wrap = True
            tf_right.margin_left = Inches(0.2)
            tf_right.margin_right = Inches(0.2)
            tf_right.margin_top = Inches(0.2)
            # 色块高度固定，不扩展高度：全部行走 _fit_text 缩字号/截断
            shown_right, fs_right, ls_right = self._fit_text(
                right_block, right_lines, 16, line_spacing=1.3, expand_height=False
            )
            for i, line in enumerate(shown_right):
                p = tf_right.paragraphs[0] if i == 0 else tf_right.add_paragraph()
                run = p.add_run()
                run.text = line
                if i == 0:
                    run.font.size = Pt(fs_right)
                    run.font.bold = True
                    run.font.color.rgb = self._color(palette, "accent")
                else:
                    run.font.size = Pt(fs_right)
                    run.font.color.rgb = self._color(palette, "text")
                p.line_spacing = ls_right

    def _insert_split_image(self, slide, image_position: str, palette: dict, slide_data: Dict = None):
        """split 布局配图区：5.6 起尝试通义万相文生图；失败降级浅色占位框"""
        slide_width = self.prs.slide_width
        tmp_path = None
        try:
            prompt = (slide_data or {}).get("image_prompt", "")
            if prompt:
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    tmp_path = tmp.name
                _generate_cover_image(prompt, tmp_path)

                if image_position == "left":
                    left = int(Inches(0.3))
                    width = int(slide_width * 0.38)
                else:
                    left = int(slide_width * 0.58)
                    width = int(slide_width * 0.38)
                slide.shapes.add_picture(tmp_path, left, Inches(1.5), width, Inches(4.5))
                return
        except Exception as e:
            logger.warning("split 配图失败，降级占位框: {}", e)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

        # 降级：浅色占位框 + 提示文字
        if image_position == "left":
            img_left = int(Inches(0.3))
            img_width = int(slide_width * 0.38)
        else:
            img_left = int(slide_width * 0.58)
            img_width = int(slide_width * 0.38)

        placeholder = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            img_left, Inches(1.5), img_width, Inches(4.5)
        )
        placeholder.fill.solid()
        placeholder.fill.fore_color.rgb = self._color(palette, "background")
        placeholder.line.color.rgb = self._color(palette, "muted")
        placeholder.line.width = Pt(1)
        tf = placeholder.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        run = p.add_run()
        run.text = "配图区"
        run.font.size = Pt(14)
        run.font.color.rgb = self._color(palette, "muted")

    def _count_wrapped_lines(self, text: str, font_size: int, box_width_pt: float) -> int:
        """估算一行文本在给定字号、下界宽度下会换行成多少显示行（保守估算）。

        按中英文混合平均字符宽度估算：中文≈字号*0.6，英文≈字号*0.4，混合≈字号*0.5。
        对极长串无空格文本可能偏乐观，但配合迭代缩字号可弥补。
        """
        if not text:
            return 1
        cn_chars = sum(1 for ch in text if '\u4e00' <= ch <= '\u9fff')
        en_chars = len(text) - cn_chars
        if cn_chars == 0 and en_chars == 0:
            return 1
        avg_char_w = (cn_chars * font_size * 0.6 + en_chars * font_size * 0.4) / max(1, len(text))
        chars_per_line = max(1, int(box_width_pt / avg_char_w))
        return max(1, -(-len(text) // chars_per_line))  # ceil division

    def _estimate_text_height(self, font_size: int, line_spacing: float, num_lines: int) -> float:
        """估算一段文本的高度（EMU）。行高≈字号*行距*1.2（1.2为行高系数）。"""
        return int(font_size * line_spacing * 1.2 * num_lines * 12700 / 72)

    # ---------- 文本填充与溢出处理 ----------
    def _fit_text(
        self,
        shape,
        lines: List[str],
        font_size: int,
        line_spacing: float = None,
        max_lines: int = None,
        min_font_size: int = None,
        expand_height: bool = True,
    ):
        """通用文本溢出处理（抽象自 _fill_lines，供所有渲染路径复用）。

        流程：估算每行换行数 → 总显示行超限时迭代缩字号（每次 -2pt，下限
        min_font_size 或 MIN_FONT_SIZE）→ 仍溢出则按剩余容量截断最后一行并加
        省略号 → 文本框高度扩展（expand_height=True 且不超出页面边界时）。

        返回 (shown_lines, final_font_size, final_line_spacing)：
        - shown_lines: 实际可容纳的文本行（可能被截断 + 省略号）
        - final_font_size: 缩字号后的最终字号
        - final_line_spacing: 自适应行距
        调用方负责按自身样式写入 shown_lines。
        """
        if not lines:
            return [], font_size, line_spacing or 1.5

        tf = shape.text_frame
        tf.word_wrap = True

        # 文本框宽度/高度（pt）
        box_width_pt = shape.width / 12700.0
        box_height_pt = shape.height / 12700.0
        # 页面尺寸（用于判断是否可扩文本框）
        page_height_pt = (self.prs.slide_height / 12700.0) if self.prs else 720.0

        max_lines = max_lines or settings.MAX_LINES_PER_SLIDE
        min_font_size = min_font_size or MIN_FONT_SIZE

        # 自适应行距（调用方未指定时）
        if line_spacing is None:
            if font_size <= 14:
                line_spacing = 1.2
            elif font_size <= 18:
                line_spacing = 1.3
            else:
                line_spacing = 1.5

        def _calc_wrap(fs: int):
            """估算给定字号下所有行的总显示行数与每行换行数"""
            total = 0
            counts = []
            for line in lines:
                wc = self._count_wrapped_lines(line, fs, box_width_pt)
                counts.append(wc)
                total += wc
            return total, counts

        total_wrap_lines, line_wrap_counts = _calc_wrap(font_size)
        current_font_size = font_size
        overflow = total_wrap_lines > max_lines

        # 迭代缩减字号，直到总换行数 ≤ max_lines 或命中 min_font_size
        if overflow:
            logger.warning(
                "内容可能溢出页面（估算 {} 显示行 > {} 行上限，字号 {}pt），开始缩减字号: {}",
                total_wrap_lines, max_lines, font_size, shape.name,
            )
            while current_font_size > min_font_size and total_wrap_lines > max_lines:
                current_font_size -= 2
                if current_font_size < min_font_size:
                    current_font_size = min_font_size
                total_wrap_lines, line_wrap_counts = _calc_wrap(current_font_size)

            overflow = total_wrap_lines > max_lines
            if overflow:
                logger.warning(
                    "字号已减至 {}pt 仍溢出（估算 {} 显示行 > {} 行上限），将截断最后一行: {}",
                    current_font_size, total_wrap_lines, max_lines, shape.name,
                )

        # 确定显示行数（不超过 max_lines，优先完整显示前面的行）
        shown_lines = []
        accumulated = 0
        for idx, (line, wc) in enumerate(zip(lines, line_wrap_counts)):
            if accumulated + wc > max_lines:
                remaining_capacity = max_lines - accumulated
                if remaining_capacity > 0:
                    # 部分容量可用，截取能容纳的字符数
                    chars_per_display_line = max(1, int(box_width_pt / (current_font_size * 0.5)))
                    truncate_chars = max(1, chars_per_display_line * remaining_capacity - 3)
                    shown_lines.append(line[:truncate_chars] + "…")
                break
            else:
                shown_lines.append(line)
                accumulated += wc

        # 文本框高度扩展：估算文本高度 > 当前框高且不超出页面时扩框
        if shown_lines and expand_height:
            total_height_pt = self._estimate_text_height(
                current_font_size, line_spacing, len(shown_lines)
            ) / 12700.0
            if total_height_pt > box_height_pt:
                # 可扩到的最大高度（不超出页面边界，保留 0.3 英寸底边距）
                max_box_height_pt = page_height_pt - 0.3 * 72
                new_box_height_pt = min(total_height_pt + 0.15 * 72, max_box_height_pt)
                new_box_height_emu = int(new_box_height_pt * 12700)
                if new_box_height_emu > shape.height:
                    shape.height = new_box_height_emu
                    logger.debug(
                        "文本框高度已从 {} 扩展至 {}emu（估算文本高度 {}pt）",
                        box_height_pt * 12700, new_box_height_emu, total_height_pt,
                    )

        return shown_lines, current_font_size, line_spacing

    def _fill_lines(self, shape, lines: List[str], font_size: int, bold: bool, color: RGBColor):
        """将多行文本填入占位符；溢出处理统一委托 _fit_text。

        改进点：
        1. 单行超长检测：估算每行实际换行数，避免单行过长导致整体溢出
        2. 迭代字号缩减：当总换行数超标时逐档下调字号（每次-2pt），而非单纯按行数比例缩放
        3. 行间距自适应：字号≤14pt 时行距1.2，15-18pt 时 1.3，其余 1.5，避免小型文本浪费垂直空间
        4. 文本框高度扩展：在不超出页面边界的前提下，允许占位符高度随内容增长
        5. 截断+省略号：字号减至最小仍溢出时，按剩余容量截断最后一行并添加省略号
        """
        if not lines:
            return

        tf = shape.text_frame
        tf.word_wrap = True
        tf.clear()
        first_p = tf.paragraphs[0]

        shown_lines, final_font_size, line_spacing = self._fit_text(shape, lines, font_size)

        # 填入文本
        for i, line in enumerate(shown_lines):
            p = first_p if i == 0 else tf.add_paragraph()
            p.text = line
            self._apply_paragraph(p, final_font_size, bold, color, line_spacing)

    # ---------- 页码 ----------
    def _add_page_number(self, prs, slide, page_num: int):
        """右下角页码，10pt 灰色 #999999（5.8 P2-5：清空母版自带页码占位符，避免错位重复显示）"""
        width, height = prs.slide_width, prs.slide_height

        # 母版 layout 自带 SLIDE_NUMBER 占位符（idx=12，位于右侧中部），清空其文本避免重复/错位显示
        for ph in slide.shapes.placeholders:
            if ph.placeholder_format.idx == _PAGE_NUMBER_PH_IDX:
                ph.text_frame.clear()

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
        """查找正文占位符（非标题、且非日期/页脚/页码的第一个 body 占位符）。

        跳过 DATE/FOOTER/SLIDE_NUMBER 等非正文占位符，避免 business_red 等模板
        布局中这些占位符排在 BODY 之前时被误当作正文（填充后不显示）。
        """
        skip_types = {
            PP_PLACEHOLDER.DATE,
            PP_PLACEHOLDER.FOOTER,
            PP_PLACEHOLDER.SLIDE_NUMBER,
        }
        for shape in slide.shapes.placeholders:
            idx = shape.placeholder_format.idx
            ptype = shape.placeholder_format.type
            if idx != 0 and ptype not in skip_types:
                return shape
        return None

    def _ensure_title(self, slide, palette: dict):
        """确保有标题形状：有标题占位符则返回，否则自绘标题文本框。

        兼容 business_red 等模板 content/quote/data/end 布局无 idx0 标题占位符的情况，
        自绘文本框位置与 _LAYOUT_PLACEHOLDER_RECTS 的 content 布局一致。
        """
        title = slide.shapes.title
        if title is not None:
            return title
        box = slide.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(12.3), Inches(1.0))
        box.name = "TITLE_FALLBACK"
        return box

    def _ensure_body(self, slide, top: float = 1.95, height: float = 5.0,
                     left: float = 0.5, width: float = 12.3):
        """确保有正文形状：有正文占位符则返回，否则自绘文本框（兼容无正文占位符的模板布局）"""
        body = self._get_body_placeholder(slide)
        if body is not None:
            return body
        return slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))

    # ---------- 字体/段落格式化 ----------
    def _format_shape(self, shape, font_size: int, bold: bool, color: RGBColor, align: PP_ALIGN):
        """格式化占位符全部段落"""
        tf = shape.text_frame
        for p in tf.paragraphs:
            p.alignment = align
            p.line_spacing = 1.5
            for run in p.runs:
                self._apply_font(run, font_size, bold, color)

    def _apply_paragraph(self, paragraph, font_size: int, bold: bool, color: RGBColor, line_spacing: float = 1.5):
        """格式化单个段落。行距默认 1.5；_fill_lines 增强溢出处理时可传入自适应值。"""
        paragraph.line_spacing = line_spacing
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