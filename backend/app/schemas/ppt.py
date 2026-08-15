"""PPT相关的Pydantic Schema定义"""

from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator


# ========== 请求Schema ==========

class GenerateOutlineIn(BaseModel):
    """生成大纲请求"""
    theme: str = Field(..., min_length=1, max_length=200, description="PPT主题")
    keywords: Optional[List[str]] = Field(None, description="附加关键词")
    template: Optional[str] = Field("business_blue", description="模板标识")
    slide_count: Optional[int] = Field(10, description="目标页数（越界由服务层自动修正到 5-20）")
    extra_requirements: Optional[str] = Field("", description="额外要求")

    @field_validator('template')
    @classmethod
    def validate_template(cls, v):
        """模板非法值回退默认 business_blue（契约：template 非法值回退默认）"""
        if v not in ['business_blue', 'safety_orange', 'tech_green']:
            return 'business_blue'
        return v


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
    created_at: datetime
    updated_at: Optional[datetime]