"""PPT模板服务 - 管理PPT模板文件和布局映射"""

import json
from typing import Dict, List, Optional
from pathlib import Path

from app.core.config import settings


class PPTTemplateService:
    """PPT模板管理服务"""
    
    def __init__(self):
        self.template_dir = Path(settings.PPT_TEMPLATE_DIR)
        self.mapping_file = self.template_dir / "template_mapping.json"
        self._templates: Optional[Dict] = None
    
    def _load_mapping(self) -> Dict:
        """加载模板映射配置"""
        if self._templates is None:
            try:
                with open(self.mapping_file, 'r', encoding='utf-8') as f:
                    self._templates = json.load(f)
            except FileNotFoundError:
                # 如果映射文件不存在，返回空字典
                self._templates = {}
            except json.JSONDecodeError:
                # 如果JSON格式错误，返回空字典
                self._templates = {}
        
        return self._templates
    
    def list_templates(self) -> List[Dict]:
        """获取所有模板列表"""
        mapping = self._load_mapping()
        templates = []
        
        for template_id, template_info in mapping.items():
            template_path = self.template_dir / f"{template_id}.pptx"
            
            templates.append({
                "id": template_id,
                "name": template_info.get("name", template_id),
                "description": template_info.get("description", ""),
                "preview": template_path.exists()  # 是否有预览文件
            })
        
        return templates
    
    def get_layout_index(self, template_id: str, layout_key: str) -> Optional[int]:
        """获取指定模板的布局索引"""
        mapping = self._load_mapping()
        
        if template_id not in mapping:
            return None
        
        layouts = mapping[template_id].get("layouts", {})
        return layouts.get(layout_key)
    
    def get_template_path(self, template_id: str) -> Optional[str]:
        """获取模板文件的绝对路径"""
        template_path = self.template_dir / f"{template_id}.pptx"
        
        if template_path.exists():
            return str(template_path.absolute())
        
        return None
    
    def validate_template(self, template_id: str) -> bool:
        """验证模板是否存在且有效"""
        mapping = self._load_mapping()
        
        # 检查模板是否在映射中
        if template_id not in mapping:
            return False
        
        # 检查模板文件是否存在
        template_path = self.template_dir / f"{template_id}.pptx"
        return template_path.exists()
    
    def get_default_template(self) -> str:
        """获取默认模板ID"""
        mapping = self._load_mapping()
        
        # 如果business_blue存在，使用它作为默认
        if "business_blue" in mapping:
            return "business_blue"
        
        # 否则返回第一个可用的模板
        for template_id in mapping.keys():
            template_path = self.template_dir / f"{template_id}.pptx"
            if template_path.exists():
                return template_id
        
        # 如果都没有，返回默认值
        return "business_blue"