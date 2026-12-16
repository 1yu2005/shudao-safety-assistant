---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: 1e6681906ba353515652363d40e031ff_125bbe60f90911f1b4df52540072b1e8
    ReservedCode1: kxh/G+n9vB9V+GdjM1FvOtN1LzrWDppIYwYgwkpQF6m6z6Ya7TRmZNWeVaaISD3OcXjcAc+wSUdCq+HPE9f55AhmK6JRvO78rwSslCSYF8Moddt0Q7xJ4ST2U3HBbZOJTYPzmBtAz8LySYs8w/yBkECPmXt9RDnSqv5vNgIa2bMxWhVNBJsBdaqcEPA=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: 1e6681906ba353515652363d40e031ff_125bbe60f90911f1b4df52540072b1e8
    ReservedCode2: kxh/G+n9vB9V+GdjM1FvOtN1LzrWDppIYwYgwkpQF6m6z6Ya7TRmZNWeVaaISD3OcXjcAc+wSUdCq+HPE9f55AhmK6JRvO78rwSslCSYF8Moddt0Q7xJ4ST2U3HBbZOJTYPzmBtAz8LySYs8w/yBkECPmXt9RDnSqv5vNgIa2bMxWhVNBJsBdaqcEPA=
---

# 蜀道安全助手（ShuDao Safety Assistant）

面向公路工程施工场景的**安全管理平台**：把「隐患上报 → 派单 → 整改 → 验收」的全流程闭环、AI 图像隐患识别、RAG 安全知识问答、AI PPT 工坊与数据看板整合进一个 Web 应用。

后端基于 FastAPI 异步栈，前端为 Vue 3 + TypeScript，AI 侧由本地部署的 BGE 向量/精排模型 + Milvus Lite 向量库 + 通义千问（qwen-plus / qwen-flash）+ 智谱 GLM-4.6V 视觉模型构成，配套 7 类安全法规知识库（约 315 份 PDF）与离线 RAG 评测集，Docker Compose 四服务一键编排。

---

## 目录

- [1. 项目背景与定位](#1-项目背景与定位)
- [2. 功能特性](#2-功能特性)
- [3. 技术架构](#3-技术架构)
- [4. 角色与权限](#4-角色与权限)
- [5. 目录结构](#5-目录结构)
- [6. 快速开始](#6-快速开始)
- [7. 配置说明](#7-配置说明)
- [8. 知识库与 RAG 评测](#8-知识库与-rag-评测)
- [9. API 概览](#9-api-概览)
- [10. 测试与 CI/CD](#10-测试与-cicd)
- [11. 运维与部署](#11-运维与部署)
- [12. 文档索引](#12-文档索引)
- [13. 已知限制与注意事项](#13-已知限制与注意事项)
- [14. 免责声明](#14-免责声明)

---

## 1. 项目背景与定位

公路工程施工具有作业面分散、分包队伍多、隐患整改依赖线下台账的特点，普遍存在「上报慢、派单乱、整改无跟踪、验收无留痕、安全知识查不全」的问题。

本项目以「**一条数据贯穿隐患全生命周期，一套知识库支撑所有安全问答**」为目标：

- 一线员工用手机拍一张图即可上报隐患，AI 自动判定违规区域并预填表单；
- 安全员在同一平台完成派单、跟踪、验收，全流程留痕可审计；
- 安全知识（法律法规、部门规章、应急预案、事故案例）通过 RAG 问答秒级定位到具体条文并给出引用来源；
- 安全培训 PPT 由 AI 一键生成，直接下载使用。

## 2. 功能特性

### 2.1 隐患闭环管理（核心业务）

隐患状态机（`backend/app/services/hazard_service.py` 严格校验，越权/越序操作返回 403/400）：

```
pending(待处理) ──派单──> processing(处理中) ──整改反馈──> reviewing(待验收)
                                                   │
                                        验收通过 ───┴─── 验收驳回
                                            │                │
                                        closed(已闭环)   rejected(已驳回) ──重新整改──> reviewing
```

| 功能 | 说明 | 可用角色 |
| --- | --- | --- |
| 隐患上报 | 文字描述（必填，≤2000 字）、现场图片、位置、隐患等级（重大/较大/一般/轻微）、类型分类 | employee / safety_officer / admin |
| 隐患列表 | 分页 + 状态/等级/类型/时间多条件筛选，按状态与创建时间建有联合索引 | 全部（员工仅见与我相关） |
| 隐患详情 | 完整信息 + 处理进度时间线 | 参与人及管理角色 |
| 派单 | 指派安全员为责任人，设置整改期限（不超过创建时间 +30 天） | admin / safety_officer |
| 整改反馈 | 整改描述 + 整改后照片，rejected 状态可再次整改 | 被指派责任人 |
| 验收 | 通过进入已闭环；驳回必须填写驳回原因，状态回落 rejected | admin / safety_officer，且**禁止验收自己整改的隐患**（职责分离） |

### 2.2 AI 隐患识别（YOLO + VLM 双阶段）

`backend/app/services/hazard_recognizer.py`：YOLOv8 定位候选目标 → 按置信度裁剪区域 → GLM-4.6V 逐区域语义判定是否违规 → Pillow 在原图画红框并加中文原因标签 → 返回原图、标注图与表单预填建议（标题、描述、隐患类型、等级）。

容错设计：单区域 VLM 失败仅降级为 YOLO 框；VLM 全失败仍返回标注图与空建议，不阻断上报流程；中文字体加载失败自动降级为英文标签。

### 2.3 AI 助手（RAG 安全问答）

- 混合检索：BGE 向量召回 Top-20 + BM25 关键词召回 Top-5 → RRF 融合（k=60，取前 10）→ BGE-reranker-base 精排 Top-5 → 分数阈值 0.3 过滤噪声；
- 生成：qwen-plus（备用 qwen-flash 自动切换），temperature 0.1，SSE 流式输出，首字延迟目标 ≤3 秒；
- 引用：每条回答标注来源文档与条文号，前端可跳转查看知识库原文（`/source`）；
- 防幻觉：System Prompt 硬约束「只依据参考资料回答，覆盖不到就回答知识库暂无相关内容」，并在回答末尾附「AI 回答仅供参考」声明；
- 会话能力：多轮上下文（最近 5 轮）、重新生成、点赞/踩、编辑/删除消息及其后续、会话重命名与删除、回答分享链接（免登录只读查看）。

### 2.4 PPT 工坊（双引擎生成）

```
主题输入 → LLM 生成大纲 JSON（RAG 注入安全法规片段）→ 前端可视化编辑确认
        → 逐页生成内容 → 引擎调度：百度千帆 AI PPT（主）/ 本地 python-pptx（兜底）
        → 在线预览（pptxjs 渲染）→ 下载 .pptx
```

- 状态机：`outlining → outline_confirmed → generating → completed / failed`；
- 布局能力：10 种页面布局（封面/目录/单栏/双栏/图文分栏/引用/数据/人物/对比/结尾），支持 `image_prompt`、`image_position`、`accent_color`、`background_style` 等视觉字段；
- 模板：内置 6 套（蜀道商务蓝、商务深蓝、商务红、商务暖色、安全警示橙、科技极简），管理员可上传自定义模板并设默认；
- 额度治理：千帆每日调用额度由 Redis 计数控制，额度耗尽自动回退本地引擎，前端可查 `GET /api/v1/ppt/quota`。

### 2.5 数据看板

隐患总量、状态分布、等级分布、分类占比、上报/闭环趋势、按部门与按地点统计、整改率指标，ECharts 渲染，接口见 `/api/v1/hazards/stats/*`。

### 2.6 消息通知中心

顶栏铃铛未读数、通知列表（分页/仅未读）、单条与全部已读、单条删除与清空；所有查询强制以 JWT 用户身份过滤，越权访问统一返回 404。

### 2.7 管理员模块

用户管理（注册审批、启用/禁用、角色变更）、控制台（审计日志、看板汇总、LLM 成本统计、AI 反馈统计）、知识库管理（文档列表、删除、一键重建索引）、PPT 模板管理。

### 2.8 安全与合规能力

| 能力 | 实现 |
| --- | --- |
| 认证 | JWT 双令牌：access 2 小时 + refresh 7 天，Redis 白名单校验 jti，退出即失效 |
| 密码 | bcrypt 哈希；登录失败 5 次锁定 15 分钟；密码重置令牌 30 分钟过期 |
| 权限 | RBAC 三角色 + `ROLE_PERMISSIONS` 权限动作表，依赖注入式 `require_role` / `require_permission` |
| 注册管控 | 注册审批开关（`REGISTER_APPROVAL_ENABLED`），待审批账号不可登录 |
| 限流 | 滑动窗口限流（登录/对话/识别/PPT 分接口配额） |
| 审计 | 敏感操作写入 `audit_logs`，含操作人、动作、目标、IP、结果 |
| 可观测 | 每请求 `X-Trace-Id`、结构化/文本双格式日志、字段脱敏、Prometheus `/metrics` |
| 传输与响应 | CORS 白名单、CSP / X-Frame-Options / nosniff / Referrer-Policy 安全响应头 |
| 数据治理 | 审计日志、聊天消息、PPT 文件、通知、LLM 日志分级保留期 + 清理脚本 |

## 3. 技术架构

### 3.1 总体架构

```
┌──────────────────────────────────────────────────────────────┐
│  浏览器（Vue 3 SPA）                                          │
│  Dashboard / 隐患 / 识别 / AI 助手 / PPT 工坊 / 管理后台        │
└───────────────────────────┬──────────────────────────────────┘
                            │ HTTP + SSE（/api/*）
┌───────────────────────────▼──────────────────────────────────┐
│  Nginx（frontend 容器，:80）                                  │
│  静态资源 + /api 反向代理（proxy_buffering off 支持 SSE）      │
└───────────────────────────┬──────────────────────────────────┘
                            │
┌───────────────────────────▼──────────────────────────────────┐
│  FastAPI（backend 容器，:8000，应用工厂 create_app）           │
│  api/v1 路由 17 个模块 → services 业务层 → models(ORM)         │
│  core：config / database / redis / security / permissions /   │
│        rate_limit / log_masking / metrics / trace / response  │
└───────┬───────────────┬───────────────┬──────────────────────┘
        │               │               │
   MySQL 8.0        Redis 7         Milvus Lite
   （业务数据）    （缓存/限流/     （向量库，1024 维
                    白名单/配额）    IVF_FLAT + COSINE）
                        │
              ┌─────────▼─────────┐
              │ AI 引擎层          │
              │ BGE Embedding     │
              │ BGE Reranker      │
              │ qwen-plus / flash │
              │ GLM-4.6V / YOLOv8 │
              │ 千帆 AI PPT        │
              └───────────────────┘
```

### 3.2 技术栈

| 层次 | 技术 |
| --- | --- |
| 前端 | Vue 3.5、TypeScript、Vite 8、Element Plus 2.14、Pinia、Vue Router 4、Axios、ECharts 6、marked + highlight.js、pptxjs（PPT 在线预览） |
| 后端 | Python 3.12、FastAPI 0.115、SQLAlchemy 2.0（asyncmy 异步驱动）、Pydantic v2、Alembic、sse-starlette、loguru、prometheus-client |
| 数据 | MySQL 8.0（utf8mb4）、Redis 7（AOF 持久化） |
| 检索 | Milvus Lite（pymilvus + milvus-lite）、sentence-transformers、jieba、rank-bm25 |
| AI | 通义千问 qwen-plus（主）/ qwen-flash（备）、智谱 GLM-4.6V（VLM）、百度千帆 AI PPT、BGE-large-zh-v1.5、BGE-reranker-base、YOLOv8、python-pptx |
| 运行时 | PyTorch 2.11.0+cu128（GPU，自动回退 CPU）、CUDA 12.8 |
| 部署 | Docker Compose（mysql + redis + backend + frontend 四服务）、Nginx |

### 3.3 关键工程实践

- **应用工厂**：`create_app()` 工厂函数延迟创建实例，便于测试替换配置；中间件顺序为 trace_id → CORS → Metrics → 安全响应头。
- **统一信封**：所有接口返回 `{code, message, data}`，`code=0` 为成功；业务异常 `BizException(code, message, http_status)` 由全局处理器统一转换。
- **异步会话注入**：每请求一个 `AsyncSession`（`Depends(get_db)`），连接池 `DB_POOL_SIZE=10 / DB_MAX_OVERFLOW=20`。
- **AI 层解耦**：`app/rag/` 与 PPT 生成器不依赖 FastAPI，可用 CLI 单独运行（知识库重建、离线评测）。
- **成本治理**：所有 LLM 调用落 `llm_call_logs`（场景、模型、tokens、成本、耗时、prompt 哈希、状态），相同 prompt 命中 Redis 缓存（TTL 300s），并输出 Prometheus 指标与管理员成本报表。
- **进度可追溯**：Alembic 版本化迁移 7 个 revision，容器入口 `docker-entrypoint.sh` 先迁移后启动。

## 4. 角色与权限

| 角色 | 标识 | 定位 |
| --- | --- | --- |
| 管理员 | `admin` | 全局管理：用户/角色/审批、知识库、PPT 模板、审计、成本；同时拥有隐患全流程权限 |
| 安全员 | `safety_officer` | 业务核心：派单、整改跟踪、验收、全量统计 |
| 普通员工 | `employee` | 上报隐患、整改自己名下隐患、使用 AI 助手与 PPT 工坊 |

默认种子账号（`database/init_data.sql`，初始密码均为 `admin123`，**上线前必须修改**）：

| 用户名 | 姓名 | 角色 | 部门 |
| --- | --- | --- | --- |
| admin | 系统管理员 | admin | 信息中心 |
| zhangsan | 张三 | safety_officer | 安全监察部 |
| lisi | 李四 | employee | 工程管理部 |
| wangwu | 王五 | safety_officer | 安全监察部 |

## 5. 目录结构

```
shudao-safety-assistant/
├── backend/                        FastAPI 后端
│   ├── app/
│   │   ├── main.py                 应用工厂、中间件、异常、启动预热
│   │   ├── api/v1/                 路由：auth users hazards hazard_stats recognition
│   │   │                           ai_chat ai_session ai_share ppt kb notifications
│   │   │                           admin upload health
│   │   ├── core/                   配置/数据库/Redis/安全/权限/限流/日志脱敏/指标/追踪
│   │   ├── models/                 ORM：用户、隐患、会话消息、PPT、通知、审计、LLM 日志等
│   │   ├── schemas/                Pydantic 请求响应模型
│   │   ├── services/               业务：隐患、识别、聊天、RAG、PPT（本地+千帆）、审计、通知
│   │   ├── rag/                    知识库加载、Embedding、检索器、Reranker、向量库
│   │   └── templates/ppt/          6 套 PPT 模板 + 布局映射
│   ├── knowledge_base/             7 类目录组织的安全法规/标准/预案/案例 PDF（本地保留，不入库）
│   ├── migrations/                 Alembic 迁移
│   ├── scripts/                    备份、过期数据清理
│   ├── tests/                      pytest 用例
│   ├── wheels/linux/               离线 wheel 预下载（本地保留，不入库）
│   ├── Dockerfile                  基于 CUDA 12.8 运行时镜像
│   └── requirements*.txt / alembic.ini / pyproject.toml
├── frontend/                       Vue 3 前端
│   ├── src/
│   │   ├── views/                  登录注册、看板、隐患列表/详情/识别、AI 助手、PPT 工坊、个人中心
│   │   ├── views/admin/            用户管理、控制台、知识库管理、PPT 模板管理
│   │   ├── api/                    axios 封装与各模块接口
│   │   ├── layouts/ components/ store/ router/ styles/ utils/
│   ├── nginx.conf                  SPA 回退 + /api 代理 + SSE 配置
│   └── Dockerfile / vite.config.ts / package.json
├── database/                       schema.sql、init_data.sql、分阶段迁移 SQL
├── docker/                         docker-compose.yml、docker-compose.prod.yml
├── rag_eval/                       RAG 离线评测：测试集构建、评测脚本、报告
├── .github/                        CI 工作流与 dependabot 配置
├── DEPLOY.md                       部署与故障排查
└── .env.example                    环境变量模板
```

除上述代码与配置外，`backend/wheels/`、`backend/knowledge_base/`、`docs/` 及若干本地草稿均在 `.gitignore` 中排除，仅保留在本地，不影响克隆仓库后的开发与部署（详见第 13 章）。

## 6. 快速开始

### 6.1 前置条件

| 项 | 要求 |
| --- | --- |
| Docker | Docker 24+ / Compose v2（Docker Desktop 或 Linux Docker） |
| GPU | NVIDIA 驱动 ≥550、CUDA 12.8 兼容（GPU 方案；无 GPU 可改用 CPU 方案，见下文） |
| Python | 3.12+（本地开发模式） |
| Node.js | 18+（本地开发模式） |
| 模型文件 | 本地 BGE 模型目录：`bge-large-zh-v1.5`、`bge-reranker-base` |
| 磁盘 | 建议 ≥30 GB（镜像 + 模型 + 知识库） |

### 6.2 Docker 一键部署（推荐）

> 所有 `docker compose` 命令**必须在项目根目录执行**（`build: ../backend` 为相对路径，且需读取根目录 `.env`）。

```powershell
# 1. 准备环境变量，填入真实 API Key 与 BGE 模型绝对路径
Copy-Item .env.example .env

# 2. 创建 Milvus Lite 宿主目录（bind mount 前提）
New-Item -ItemType Directory -Path backend\milvus_data.db -Force

# 3. 验证容器内 GPU 可见（可选，失败见 DEPLOY.md）
docker run --rm --gpus all nvidia/cuda:12.8.1-base-ubuntu22.04 nvidia-smi

# 4. 构建并启动（torch cu128 体积大，首次构建较慢）
docker compose --env-file .env -f docker/docker-compose.yml build
docker compose --env-file .env -f docker/docker-compose.yml up -d

# 5. 查看状态与日志（backend 首次加载 BGE 模型约 1-2 分钟）
docker compose -f docker/docker-compose.yml ps
docker compose -f docker/docker-compose.yml logs -f backend
```

启动完成后访问 **http://localhost**，使用 `admin / admin123` 登录。

服务与端口：frontend(Nginx) `80`、backend `8000`、MySQL `3306`、Redis `6379`；接口文档 http://localhost/docs 。

首次启动时 MySQL 会执行 `database/schema.sql` 与 `database/init_data.sql` 完成建表与种子数据（仅空数据卷时执行）。

### 6.3 本地开发模式

适合前后端分离调试（MySQL/Redis 仍可用 Docker 提供）。

```powershell
# 后端：backend/ 目录
python -m venv venv
venv\Scripts\pip install -r requirements.txt     # GPU 版 torch 需加 --extra-index-url https://download.pytorch.org/whl/cu128
venv\Scripts\python -m uvicorn app.main:app --reload --port 8000

# 前端：frontend/ 目录
npm install
npm run dev      # http://localhost:5173，/api 代理到 8000
```

注意：Docker 全栈模式与本地开发模式**不可同时运行**，二者共享 `backend/milvus_data.db` 与同一份 MySQL 数据，会互相冲突。

### 6.4 无 GPU 环境

`backend/Dockerfile` 提供降级路径：基础镜像改为 `python:3.11-slim`、移除 `deploy.resources.reservations` 的 GPU 段，模型加载层的设备选择函数会自动回退到 CPU（推理变慢，功能不受影响）。

### 6.5 常见启动问题

| 现象 | 排查方向 |
| --- | --- |
| 容器内 `nvidia-smi` 失败 | 宿主机驱动 <550 或缺少 `nvidia-container-toolkit` |
| 端口占用 | 80 / 8000 / 3306 / 6379 被本机其他服务占用 |
| 知识库为空、AI 回答「知识库暂无相关内容」 | 执行知识库重建（见 §8） |
| AI 回答不流式、一次性返回 | Nginx `proxy_buffering` 必须为 off |
| 上传图片 404 | 确认 `/uploads/` 代理与 `UPLOAD_DIR` 挂载一致 |
| 接口返回 429 | 检查 `REDIS_URL` 与 `RATE_LIMIT_*` 配置 |
| 登录后 2 小时失效 | access token 过期属预期行为，前端用 refresh token 自动续期 |

更多排查项见 [DEPLOY.md](DEPLOY.md)。

## 7. 配置说明

配置统一由 `backend/app/core/config.py` 的 `Settings` 读取根目录 `.env`，模板见 [.env.example](.env.example)。常用项：

| 分类 | 变量 | 说明 |
| --- | --- | --- |
| 基础 | `DATABASE_URL` / `DATABASE_URL_SYNC` | MySQL 异步 / 同步连接串 |
| 基础 | `REDIS_URL` | Redis 连接串（限流、白名单、配额、LLM 缓存） |
| 安全 | `JWT_SECRET` | JWT 签名密钥，生产必须更换 |
| 安全 | `ACCESS_TOKEN_EXPIRE_MINUTES` (120) / `REFRESH_TOKEN_EXPIRE_DAYS` (7) | 双令牌有效期 |
| 安全 | `LOGIN_FAIL_MAX_ATTEMPTS` (5) / `LOGIN_LOCK_SECONDS` (900) | 登录失败锁定策略 |
| 安全 | `REGISTER_APPROVAL_ENABLED` | 注册是否需管理员审批 |
| 安全 | `CORS_ORIGINS` | 前端域名白名单，禁止使用 `*` |
| AI | `DASHSCOPE_API_KEY` / `QWEN_FLASH_API_KEY` / `VLM_API_KEY` | 通义千问主备与视觉模型密钥 |
| AI | `BGE_LARGE_PATH` / `BGE_RERANKER_PATH` | 本地 BGE 模型目录（compose 只读挂载） |
| AI | `RAG_TOP_K` (5) / `RAG_FALLBACK_ENABLED` | 检索片段数与降级开关 |
| AI | `LLM_LOG_ENABLED` / `LLM_CACHE_TTL_SECONDS` / `LLM_PRICE_*` | 成本治理与计费单价 |
| PPT | `QIANFAN_PPT_API_KEY` / `QIANFAN_PPT_DAILY_LIMIT` (10) / `QIANFAN_PPT_TPL_ID` | 千帆 AI PPT 接入与额度 |
| 限流 | `RATE_LIMIT_LOGIN_MAX` / `RATE_LIMIT_CHAT_MAX` / `RATE_LIMIT_RECOGNITION_MAX` / `RATE_LIMIT_PPT_MAX` / `RATE_LIMIT_WINDOW_SECONDS` | 分接口滑动窗口限流 |
| 保留 | `RETENTION_*_DAYS` | 审计/消息/PPT/通知/LLM 日志保留天数 |
| 观测 | `LOG_FORMAT` (text/json) / `METRICS_ENABLED` | 日志格式与 Prometheus 指标开关 |

## 8. 知识库与 RAG 评测

### 8.1 知识库构成

`backend/knowledge_base/` 按 7 类目录组织，元数据（来源、类别、章节、条文号）随分块写入向量库：

| 目录 | doc_type | chunk_size / overlap |
| --- | --- | --- |
| 01_国家级_法律法规 | law | 300 / 50 |
| 02_国家级_行政法规 | law | 400 / 60 |
| 03_国家级_部门规章与标准 | regulation | 500 / 80 |
| 04_省级_地方性法规 | law | 300 / 50 |
| 05_企业级_制度与规程 | regulation | 500 / 80 |
| 06_应急预案 | case | 800 / 120 |
| 07_典型事故案例 | case | 800 / 120 |

向量库为 Milvus Lite 本地文件（`backend/milvus_data.db`，collection `shudao_safety_kb`，1024 维，IVF_FLAT + COSINE）。

### 8.2 重建索引

```powershell
cd backend
venv\Scripts\python -m app.rag.knowledge_loader --rebuild   # 幂等：先删旧 Collection 再重建，并刷新内存 BM25 索引
```

管理员也可在「知识库管理」页面触发重建（`POST /api/v1/kb/rebuild`）。

### 8.3 离线检索评测

`rag_eval/` 提供可复现的检索质量评测（测试集 102 条，覆盖 1/2/3 个相关片段的问题）：

| 阶段 | Hit@1 | Hit@3 | Hit@5 | Recall@5 | MRR |
| --- | --- | --- | --- | --- | --- |
| 向量检索 | 44.1% | 59.8% | 64.7% | 46.9% | 0.545 |
| BM25 | 31.4% | 54.9% | 66.7% | 45.8% | 0.466 |
| **RRF 双路融合** | **48.0%** | **69.6%** | **75.5%** | **55.4%** | **0.602** |

结论：RRF 融合相对单路召回在 Hit@1 上提升约 4 个百分点、Hit@5 提升约 9 个百分点，验证了「向量召回语义 + BM25 保关键词」的互补设计。评测方法与局限（受内存限制未纳入 Reranker 阶段）详见 `rag_eval/report.md`。

```powershell
cd rag_eval
python build_testset.py     # 构建测试集
python evaluate.py          # 执行评测并生成报告
```

## 9. API 概览

- 基础路径：`/api/v1`；交互式文档：`/docs`（Swagger）、`/redoc`；
- 统一响应：`{ "code": 0, "message": "success", "data": ... }`；
- 鉴权：`Authorization: Bearer <access_token>`；响应头返回 `X-Trace-Id` 便于全链路排查；
- 分页：`data` 含 `items / total / page / page_size`。

| 模块 | 前缀 | 主要能力 |
| --- | --- | --- |
| 认证 | `/auth` | 注册、登录、刷新令牌、退出、当前用户、改密、编辑资料、忘记/重置密码 |
| 用户 | `/users` | 用户列表（派单责任人选择） |
| 文件 | `/upload` | 图片上传（类型与大小校验） |
| 隐患 | `/hazards` | 上报、列表、详情、派单、整改、验收 |
| 统计 | `/hazards/stats` | 总览、趋势、部门、地点、分类占比 |
| 识别 | `/recognition` | 图片隐患识别（YOLO + VLM） |
| AI 对话 | `/ai` | 流式问答、重新生成、反馈（赞/踩）、删除消息、引用原文 |
| 会话 | `/ai/sessions` | 新建、列表、历史、重命名、删除 |
| 分享 | `/ai/share` | 创建分享、免登录查看 |
| PPT | `/ppt` | 大纲生成/编辑、生成、状态、额度、下载、项目列表与编辑、模板管理 |
| 知识库 | `/kb` | 文档列表、删除、重建索引 |
| 通知 | `/notifications` | 列表、未读数、已读、删除、清空 |
| 管理 | `/admin` | 用户审批/禁用/改角色、审计日志、看板、LLM 成本、AI 反馈 |
| 健康 | `/health` | 探活（容器 healthcheck）与 `/metrics`（Prometheus） |

业务码约定：`0` 成功；`1001` 参数校验；`1002` 认证失败；`1003` 权限不足；`1004` 账号已存在；`1005/1006` 限流与登录锁定；`1008/1009` 审批状态异常；`2001-2007` 资源与文件错误；`3001-3007` AI 与 PPT 错误；`4001-4007` 状态机与索引错误；`5000` 服务器内部错误。

## 10. 测试与 CI/CD

### 10.1 测试

```powershell
cd backend
venv\Scripts\python -m pytest            # 用例位于 backend/tests
venv\Scripts\python -m ruff check app scripts tests
```

覆盖重点：认证流程、RBAC 越权、隐患状态机、PPT 状态机、千帆 PPT 服务、AI 消息删除与重新生成、日志脱敏。

### 10.2 CI/CD（`.github/workflows`）

| 工作流 | 触发 | 内容 |
| --- | --- | --- |
| `quality-gate.yml` | push / PR (main) | Ruff 静态检查 |
| `test.yml` | push / PR (main) | pytest（内置 MySQL/Redis service）与覆盖率 |
| `build-image.yml` | push main / tag `v*` | Buildx 构建并推送 backend / frontend 镜像（需 `DOCKERHUB_*` secrets） |
| `deploy.yml` | 手动触发（staging / prod） | SSH 拉取镜像并滚动重启，健康检查（需 `DEPLOY_HOST/USER/SSH_KEY/PATH`） |
| `security-scan.yml` | push + 每日定时 | pip-audit 依赖审计 + Trivy 镜像扫描 |

另有 `.github/dependabot.yml` 维护依赖更新。

## 11. 运维与部署

- **健康检查**：`GET /api/v1/health`；Prometheus 指标 `GET /metrics`（`METRICS_ENABLED=true` 时开放，含 LLM 调用量、耗时、请求指标）。
- **日志**：loguru 输出到 `backend/logs/`，按天轮转保留 14 天，支持 text/json 两种格式与敏感字段脱敏，每请求带 trace_id。
- **备份**（`backend/scripts/`）：

```powershell
cd backend
venv\Scripts\python -m scripts.backup_database --keep 14   # MySQL dump（gzip）→ backups/db/
venv\Scripts\python -m scripts.backup_files --keep 14      # 上传目录 + PPT + 模板快照 → backups/files/
venv\Scripts\python -m scripts.cleanup_old_data            # 按保留期清理过期数据
```

- **数据保留**：审计日志 365 天、聊天消息 180 天、PPT 文件 180 天、通知 90 天、LLM 日志 180 天（可通过环境变量调整）。
- **服务器建议**：8 核 16 GB（BGE + torch 常驻）起步，含 GPU 时推荐 32 GB 内存、30 GB 以上磁盘；生产部署请使用 `docker/docker-compose.prod.yml` 并修改全部默认密码与密钥。
- **迁移**：容器启动自动执行 `alembic upgrade head`；本地可 `venv\Scripts\python -m alembic upgrade head`。

## 12. 文档索引

| 文档 | 内容 |
| --- | --- |
| [DEPLOY.md](DEPLOY.md) | 服务器要求、GPU 校验、启动步骤、备份、故障排查 |
| [知识库重建说明.md](知识库重建说明.md) | 语料目录组织、分块与向量库重建流程 |
| [rag_eval/report.md](rag_eval/report.md) | 检索链路离线评测结果 |
| [.env.example](.env.example) | 全量环境变量模板与注释 |

## 13. 已知限制与注意事项

- **离线依赖不入库**：`backend/wheels/`（约 4 GB，含 torch cu128 及其 CUDA 运行库，单文件最大 782 MB）已在 `.gitignore` 排除。该目录仅用于构建镜像时断网 `--no-index` 安装；联网环境可跳过，或自行下载后放回，亦可改用镜像源加速。
- **知识库语料不入库**：`backend/knowledge_base/`（约 316 份 PDF）已在 `.gitignore` 排除，其中的法规、标准、预案与案例仅供学习演示，请自行确认再分发权限后放入该目录。
- **模型文件不入库**：`yolov8n.pt` 随仓库提供；BGE 两个模型目录需本地准备，通过 `.env` 中的路径挂载进容器。
- **密钥不入库**：`.env` 已在 `.gitignore` 排除，请仅在 `.env.example` 中维护占位符，切勿提交真实密钥。
- **未纳入版本库的本地内容**：`backend/wheels/`、`backend/knowledge_base/`、`docs/`、`启动指南.md`、`使用说明书.md`、`PPT_QIANFAN_REVIEW.md`、`IDEA.md`，以及缓存与构建日志（`.pytest_cache/`、`__pycache__/`、`build_frontend.log` 等）。当前仓库跟踪文件约 185 个、体积约 32 MB，可直接推送 GitHub。
- **Git 历史**：构建历史中曾出现的离线依赖包与语料已从全部提交中剔除，克隆后不会拉取上述大文件。
- **许可证**：仓库暂未附带 LICENSE 文件，对外开源前请补充明确的许可协议。

## 14. 免责声明

本项目为面向公路工程施工安全管理的技术演示与实践工程，AI 生成的隐患判定、法规问答与培训材料**仅供参考**，不能替代专业安全评估、法定审查与企业安全管理制度。实际安全生产决策请以现行法律法规、行业标准与具备资质的专业人员意见为准。
*（内容由AI生成，仅供参考）*
