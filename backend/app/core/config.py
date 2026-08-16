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
    APP_VERSION: str = "0.1.0"  # 应用版本（Swagger / 健康检查返回）
    DEBUG: bool = True  # 调试模式：开启时打印 SQL 日志
    LOG_LEVEL: str = "INFO"
    # F2 结构化日志：text=人读文本；json=JSON 行（适合对接采集系统，如 filebeat/loki）
    LOG_FORMAT: str = "text"
    # F4 日志保留周期：文件日志按此天数滚动清理（loguru retention 语法，如 "14 days"）
    LOG_RETENTION_DAYS: int = 14
    # F4 日志滚动时机：按天滚动（保留周期为 0 时禁用文件日志）
    LOG_ROTATION_TIME: str = "00:00"
    # F3 指标导出：是否注册 Prometheus /metrics 端点
    METRICS_ENABLED: bool = True
    # CORS 允许来源（D7 生产限制）：逗号分隔的域名白名单。
    # 开发默认 localhost:5173（Vite）；生产环境通过 .env / docker-compose 覆盖为真实前端域名。
    # 注意：后端使用 Bearer Token 而非 Cookie，allow_credentials 恒为 False，
    # 白名单需显式列出可信前端域名，生产环境切勿使用 "*"。
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ---------- 数据库 ----------
    DATABASE_URL: str = ""  # 异步连接串（asyncmy 驱动），格式 mysql+asyncmy://user:pwd@host:port/db?charset=utf8mb4
    DATABASE_URL_SYNC: str = ""  # 同步连接串（pymysql 驱动），仅供 Alembic 迁移使用
    REDIS_URL: str = "redis://localhost:6379/0"  # Redis 连接地址（登出 Token 黑名单/限流/缓存存储）
    # F9 连接池：SQLAlchemy async 引擎 pool_size / max_overflow
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    # ---------- JWT 认证 ----------
    # 兼容 Day1 已使用的 JWT_SECRET，同时在代码中统一使用 JWT_SECRET_KEY。
    JWT_SECRET_KEY: str = Field("", validation_alias=AliasChoices("JWT_SECRET_KEY", "JWT_SECRET"))
    JWT_ALGORITHM: str = "HS256"  # JWT 签名算法
    JWT_EXPIRE_HOURS: int = 24  # 兼容旧配置：等效 ACCESS_TOKEN_EXPIRE_MINUTES=1440（新配置优先）
    # D2 双令牌结构：access 短时（默认 2 小时）高频校验；refresh 长时（默认 7 天）仅用于换取新 access。
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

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

    # ---------- RAG（F1 检索降级） ----------
    RAG_FALLBACK_ENABLED: bool = True  # RAG 检索失败时是否降级为基础问答（纯 LLM，不抛 500）
    RAG_TOP_K: int = 5  # RAG 检索召回片段数（top_k）

    # ---------- 文件上传 ----------
    UPLOAD_DIR: str = "uploads"  # 隐患图片上传目录（相对项目根目录）
    MAX_UPLOAD_SIZE_MB: int = 10  # 单文件上传大小上限（MB），API 文档约定单张≤10MB

    # ---------- PPT ----------
    PPT_OUTPUT_DIR: str = "output/ppt"  # 生成的 PPT 输出目录（Day 5 使用）
    PPT_TEMPLATE_DIR: str = "templates/ppt"  # PPT 模板 .pptx 存放目录（Day 5 使用）
    PPT_BATCH_SIZE: int = 3  # PPT 逐页内容生成并发批次（G1：原 ppt.py 硬编码 batch_size=3）

    # ---------- 百度千帆 AI PPT（主生成引擎，每日免费 10 次） ----------
    QIANFAN_PPT_API_KEY: str = ""  # 千帆 AI PPT key（bce-v3/ 开头；未配置时自动走本地渲染兜底）
    QIANFAN_PPT_BASE_URL: str = "https://qianfan.baidubce.com/v2/tools/ai_ppt"  # 千帆 AI PPT 端点
    QIANFAN_PPT_DAILY_LIMIT: int = 10  # 每日免费生成次数上限
    QIANFAN_PPT_TPL_ID: int = 102322  # 默认模板 id（商务风格，get_ppt_theme 查询）
    QIANFAN_PPT_STYLE_ID: int = 0  # 默认风格 id
    QIANFAN_PPT_TIMEOUT: int = 300  # SSE 生成总超时（秒），默认 5 分钟

    # ---------- PPT 渲染样式（G1 配置外置） ----------
    FONT_NAME: str = "微软雅黑"  # PPT 中英文渲染字体（latin/ea/cs 三处均设置）
    TITLE_FONT_SIZE: int = 32  # PPT 标题字号（pt），契约：32pt
    BODY_FONT_SIZE: int = 18  # PPT 正文字号（pt），契约：18pt
    MIN_FONT_SIZE: int = 10  # PPT 溢出缩减字号下限（pt）
    BRAND_BAR_WIDTH: float = 0.15  # 封面页左侧品牌条宽度（英寸）
    MAX_LINES_PER_SLIDE: int = 10  # PPT 正文占位符最大行数，超出缩减字号/截断
    MAX_TRUNCATE_LENGTH: int = 18  # 文本溢出截断长度（字符），超出加省略号
    COVER_IMAGE_POLL_INTERVAL: int = 2  # 封面图生成任务轮询间隔（秒）

    # ---------- 识别标注字体（G1 跨平台） ----------
    # 隐患识别标注用中文字体目录；Docker/Linux 部署时配置 Linux 字体路径，
    # 缺省时回退到内置 Windows 字体候选链（仅本机开发有效）。
    FONT_PATH: str = ""  # 中文字体目录（如 /usr/share/fonts/truetype/msyh 或 C:/Windows/Fonts）

    # ---------- 密码重置（B2） ----------
    # 项目暂无邮件/短信通道：忘记密码接口生成一次性 token，重置链接
    # 直接回传前端（演示/内网可用）；接入邮件网关后可改为仅发邮件。
    PASSWORD_RESET_TTL_MINUTES: int = 30  # 重置 token 有效期（分钟）
    APP_BASE_URL: str = "http://localhost:5173"  # 前端地址，用于拼接待办链接（重置/通知）

    # ---------- API 限流（D6） ----------
    RATE_LIMIT_LOGIN_MAX: int = 10  # 登录端点：每窗口每 IP 最大请求数
    RATE_LIMIT_CHAT_MAX: int = 30  # AI 对话（SSE）：每窗口每用户最大请求数
    RATE_LIMIT_RECOGNITION_MAX: int = 20  # 隐患识别：每窗口每用户最大请求数
    RATE_LIMIT_PPT_MAX: int = 10  # PPT 大纲生成：每窗口每用户最大请求数
    RATE_LIMIT_WINDOW_SECONDS: int = 60  # 限流窗口时长（秒），默认 1 分钟

    # ---------- 数据保留策略（H5） ----------
    # 清理脚本 backend/scripts/cleanup_old_data.py 按以下天数执行删除，
    # 超过保留期的历史数据会被清理，避免无限增长。
    RETENTION_AUDIT_LOGS_DAYS: int = 365  # 审计日志保留天数
    RETENTION_CHAT_MESSAGES_DAYS: int = 180  # AI 对话消息保留天数
    RETENTION_PPT_FILES_DAYS: int = 180  # PPT 文件与项目保留天数
    RETENTION_NOTIFICATIONS_DAYS: int = 90  # 消息通知保留天数
    RETENTION_LLM_LOGS_DAYS: int = 180  # LLM 调用日志保留天数（F10，成本统计窗口上限）

    # ---------- F10 AI 成本与配额 ----------
    LLM_LOG_ENABLED: bool = True  # 是否记录 LLM 调用日志（LlmCallLog 表，用于成本统计）
    LLM_TIMEOUT_SECONDS: int = 120  # LLM 调用超时（秒）
    LLM_CACHE_TTL_SECONDS: int = 300  # 大纲生成缓存有效期（秒），相同 prompt 直接命中缓存省成本
    # 计费单价（元 / 千 token），默认 qwen-plus 官方价：输入 0.0008、输出 0.002
    LLM_PRICE_PROMPT_PER_1K: float = 0.0008
    LLM_PRICE_COMPLETION_PER_1K: float = 0.002

    # ---------- F11 自动化备份 ----------
    BACKUP_DIR: str = "backups"  # 备份输出目录（数据库 dump + 文件快照）


settings = Settings()
