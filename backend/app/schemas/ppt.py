"""PPT相关的Pydantic Schema定义"""

import re
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

# 模板标识白名单字符（内置模板 business_blue 等、管理员上传的 slug 化模板均符合），
# 防止非法值携带路径穿越字符进入模板文件查找逻辑。
_TEMPLATE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,50}$")

# 生成引擎白名单：auto=自动（百度优先，失败回退本地）/ qianfan=强制百度AI / local=强制本地渲染
_ENGINE_VALUES = {"auto", "qianfan", "local"}


# ========== 请求Schema ==========

class GenerateOutlineIn(BaseModel):
    """生成大纲请求"""
    theme: str = Field(..., min_length=1, max_length=200, description="PPT主题")
    keywords: Optional[List[str]] = Field(None, description="附加关键词")
    template: Optional[str] = Field("business_blue", description="模板标识")
    slide_count: Optional[int] = Field(10, description="目标页数（越界由服务层自动修正到 5-20）")
    extra_requirements: Optional[str] = Field("", description="额外要求")
    engine: Optional[str] = Field("auto", description="生成引擎：auto/qianfan/local")

    @field_validator('template')
    @classmethod
    def validate_template(cls, v):
        """模板标识仅做格式校验：空值或非法字符回退默认 business_blue。

        具体「该模板是否存在/可用」由生成服务校验（内置映射或已上传 .pptx 文件），
        这里不再维护内置模板白名单，否则管理员上传的自定义模板会被误回退。
        """
        if v is None or not v.strip():
            return 'business_blue'
        v = v.strip()
        if not _TEMPLATE_ID_RE.match(v):
            return 'business_blue'
        return v

    @field_validator('engine')
    @classmethod
    def validate_engine(cls, v):
        """引擎非法值回退默认 auto。"""
        if v is None or v.strip() not in _ENGINE_VALUES:
            return 'auto'
        return v.strip()


class UpdateOutlineIn(BaseModel):
    """更新大纲请求"""
    outline: dict = Field(..., description="完整的大纲JSON数据")


class GenerateSlideIn(BaseModel):
    """编辑单页请求"""
    title: Optional[str] = Field(None, description="页面标题")
    bullets: Optional[List[str]] = Field(None, description="要点列表")


# ========== 响应Schema ==========

class TemplateOut(BaseModel):
    """模板信息响应"""
    id: str
    name: str
    description: str
    preview: bool


class PptProjectListItem(BaseModel):
    """PPT项目列表项（不含完整大纲，用于列表展示）"""
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    theme: str
    template: str
    status: str
    engine: Optional[str] = "auto"
    created_at: datetime
    updated_at: Optional[datetime]