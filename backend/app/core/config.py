"""应用配置管理 — 基于 pydantic-settings，自动从 .env 加载。"""

from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """全局配置单例。字段名 snake_case，自动映射大写环境变量。"""

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    # ---------- 应用基础 ----------
    APP_NAME: str = "蜀道安全助手"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "*"

    # ---------- 数据库 ----------
    DATABASE_URL: str = ""
    DATABASE_URL_SYNC: str = ""
    REDIS_URL: str = "redis://localhost:6379/0"

    # ---------- JWT 认证 ----------
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 24

    # ---------- LLM ----------
    DASHSCOPE_API_KEY: str = ""
    LLM_MODEL: str = "qwen-plus"
    ZHIPUAI_API_KEY: Optional[str] = None
    LLM_BACKUP_MODEL: Optional[str] = None

    # ---------- Embedding & Reranker ----------
    EMBEDDING_MODEL_PATH: str = ""
    RERANKER_MODEL_PATH: str = ""

    # ---------- 文件上传 ----------
    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = 50

    # ---------- PPT ----------
    PPT_OUTPUT_DIR: str = "output/ppt"
    PPT_TEMPLATE_DIR: str = "templates/ppt"


settings = Settings()
