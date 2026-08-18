"""PPT项目数据模型"""

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class PptProject(Base):
    """PPT项目表 - 存储PPT生成过程中的所有数据"""
    
    __tablename__ = "ppt_projects"
    
    # 主键
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键")
    
    # 外键
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, comment="创建人")
    
    # 基本信息
    theme = Column(String(200), nullable=False, comment="PPT主题")
    keywords = Column(JSON, nullable=True, comment="附加关键词（可选）")
    slide_count = Column(Integer, default=10, comment="目标页数（5-20）")
    template = Column(String(50), default="business_blue", comment="模板标识")
    
    # 大纲数据
    outline = Column(JSON, nullable=True, comment="大纲：title + slides数组")
    
    # 状态管理
    status = Column(String(20), default="outlining", comment="状态：outlining/outline_confirmed/generating/completed/failed")
    
    # 生成引擎选择（用户可选）：auto=自动（百度优先，失败回退本地）/ qianfan=强制百度AI / local=强制本地渲染
    engine = Column(String(20), default="auto", comment="生成引擎：auto/qianfan/local")
    
    # 文件路径
    file_path = Column(String(500), nullable=True, comment="生成后的.pptx路径")
    
    # 时间戳（与其它模型一致：使用数据库服务器时间，避免 Python 侧 utcnow 已废弃）
    created_at = Column(DateTime, server_default=func.now(), comment="创建时间")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间")
    
    # 关联关系
    user = relationship("User", back_populates="ppt_projects")
    
    def __repr__(self):
        return f"<PptProject(id={self.id}, theme='{self.theme}', status='{self.status}')>"