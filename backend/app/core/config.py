"""应用配置管理 — 基于 pydantic-settings，自动从 .env 加载。"""

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """全局配置单例。字段名 snake_case，自动映射大写环境变量。"""

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    # ---------- 应用基础 ----------
    APP_NAME: str = "蜀道安全助手"  # 应用名称（Swagger 标题等展示用）
    DEBUG: bool = True  # 调试模式：开启时打印 SQL 日志
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "*"  # 允许的跨域来源，逗号分隔；生产环境改为具体前端域名

    # ---------- 数据库 ----------
    DATABASE_URL: str = ""  # 异步连接串（asyncmy 驱动），格式 mysql+asyncmy://user:pwd@host:port/db?charset=utf8mb4
    DATABASE_URL_SYNC: str = ""  # 同步连接串（pymysql 驱动），仅供 Alembic 迁移使用
    REDIS_URL: str = "redis://localhost:6379/0"  # Redis 连接地址（登出 Token 黑名单存储）

    # ---------- JWT 认证 ----------
    # 兼容 Day1 已使用的 JWT_SECRET，同时在代码中统一使用 JWT_SECRET_KEY。
    JWT_SECRET_KEY: str = Field("", validation_alias=AliasChoices("JWT_SECRET_KEY", "JWT_SECRET"))
    JWT_ALGORITHM: str = "HS256"  # JWT 签名算法
    JWT_EXPIRE_HOURS: int = 24  # Token 有效期（小时），登录响应中的 expires_in 由它计算

    # ---------- 登录安全（D1 防暴力破解） ----------
    LOGIN_FAIL_MAX_ATTEMPTS: int = 5  # 登录失败次数阈值，达到后临时锁定
    LOGIN_LOCK_SECONDS: int = 900  # 锁定窗口时长（秒），默认 15 分钟

    # ---------- 注册审批（D9） ----------
    REGISTER_APPROVAL_ENABLED: bool = True  # 是否启用注册审批：开启时新用户待审批、不自动登录；关闭时保持「注册即登录」

    # ---------- LLM ----------
    DASHSCOPE_API_KEY: str = ""  # 通义千问 qwen-plus API Key（主模型）
    DASHSCOPE_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"  # 通义千问 API 端点
    LLM_MODEL: str = "qwen-plus"  # 主模型名
    QWEN_FLASH_API_KEY: str = ""  # qwen-flash API Key（备用模型，aigc-api 聚合端点）
    QWEN_FLASH_BASE_URL: str = "https://aigc-api.aitoolcore.com/api/v1"  # qwen-flash API 端点
    LLM_BACKUP_MODEL: str = "qwen-flash"  # 备用模型名，主模型不可用时降级

    # ---------- 隐患识别（YOLO + VLM） ----------
    YOLO_MODEL_PATH: str = "yolov8n.pt"  # YOLO 目标检测模型权重路径
    YOLO_CONFIDENCE: float = 0.25  # YOLO 检测置信度阈值
    VLM_API_KEY: str = ""  # 视觉大模型 API Key（隐患识别）
    VLM_BASE_URL: str = "https://open.bigmodel.cn/api/paas/v4"  # 视觉大模型 OpenAI 兼容端点
    VLM_MODEL: str = "glm-4.6v"  # 视觉大模型名（可切换 glm-4v / glm-4v-flash）
    VLM_MIN_CONFIDENCE: float = 0.5  # 仅对 YOLO 置信度 ≥ 该阈值的框调用 VLM
    VLM_TIMEOUT_SECONDS: int = 30  # VLM 调用超时（秒）

    # ---------- Embedding & Reranker ----------
    EMBEDDING_MODEL_PATH: str = ""  # BGE 向量模型本地路径（Day 4 加载）
    RERANKER_MODEL_PATH: str = ""  # BGE 重排模型本地路径（Day 4 加载）

    # ---------- 文件上传 ----------
    UPLOAD_DIR: str = "uploads"  # 隐患图片上传目录（相对项目根目录）
    MAX_UPLOAD_SIZE_MB: int = 10  # 单文件上传大小上限（MB），API 文档约定单张≤10MB

    # ---------- PPT ----------
    PPT_OUTPUT_DIR: str = "output/ppt"  # 生成的 PPT 输出目录（Day 5 使用）
    PPT_TEMPLATE_DIR: str = "templates/ppt"  # PPT 模板 .pptx 存放目录（Day 5 使用）


settings = Settings()
