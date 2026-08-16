# 蜀道安全助手（ShuDao Safety Assistant）

面向公路工程施工的安全管理平台：隐患上报与闭环、AI 隐患识别（YOLO+VLM）、RAG 知识问答、PPT 工坊、数据看板。

## 技术栈

- **后端**：FastAPI + SQLAlchemy(asyncmy) + Alembic + Redis + Milvus Lite + PyTorch(cu128 GPU)
- **前端**：Vue 3 + TypeScript + Vite + Element Plus + ECharts
- **AI**：通义千问（qwen-plus/qwen-flash）、智谱 GLM-4.6V、BGE Embedding/Reranker
- **部署**：Docker Compose（4 服务：mysql + redis + backend + frontend）

## 快速开始（Docker 一键部署）

> 前置：Docker 24+ / Compose v2、NVIDIA 驱动 ≥550（GPU 方案，与 `torch==2.11.0+cu128` 匹配）。

```powershell
# 1. 准备环境变量（复制模板并填入真实密钥）
Copy-Item .env.example .env

# 2. 准备 Milvus Lite 宿主目录（bind mount 前提；缺失时 Docker 会自动创建目录）
New-Item -ItemType Directory -Path backend\milvus_data.db -Force

# 3. 验证容器内 GPU 可用（失败见 DEPLOY.md 排查）
docker run --rm --gpus all nvidia/cuda:12.8.1-base-ubuntu22.04 nvidia-smi

# 4. 构建并启动（torch cu128 体积大，首次构建较慢）
docker compose --env-file .env -f docker/docker-compose.yml build
docker compose --env-file .env -f docker/docker-compose.yml up -d

# 5. 查看状态与日志（backend 首次加载 BGE 模型需 1-2 分钟）
docker compose -f docker/docker-compose.yml ps
docker compose -f docker/docker-compose.yml logs -f backend
```

访问 **http://localhost**（默认账号 admin / admin123）。

## 开发模式

```powershell
# 后端（backend/ 目录）
venv\Scripts\python -m uvicorn app.main:app --reload --port 8000

# 前端（frontend/ 目录）
npm run dev   # http://localhost:5173（代理 /api 到 8000）
```

## 目录结构

```
backend/         FastAPI 后端（API / services / rag / models / migrations）
frontend/        Vue3 前端（views / api / router / layouts）
docker/          docker-compose.yml（4 服务编排）
database/        MySQL 初始化 SQL（schema + seed）
docs/            需求 / 接口 / 开发流程 / 提示词文档
```

## 文档

- 部署与运维：`DEPLOY.md`
- 接口文档：`docs/03_API接口文档.md`
- 产品需求：`docs/01_PRD_产品需求文档.md`
