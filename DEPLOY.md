# 部署与运维指南（DEPLOY.md）

## 一、服务器要求

| 项目 | 最低要求 | 推荐 |
| --- | --- | --- |
| CPU | 8 核 | 16 核 |
| 内存 | 16 GB（BGE 模型 + torch 常驻） | 32 GB |
| GPU | NVIDIA（CUDA 12.8 兼容，驱动 ≥550） | RTX 3060 及以上 |
| 磁盘 | 30 GB（torch cu128 镜像约 8 GB） | 100 GB |
| 系统 | Docker 24+ / Compose v2 | Linux 或 Windows + Docker Desktop(WSL2) |

> 无 GPU 服务器：删除 `docker-compose.yml` 中 backend 的 `deploy` 块，并将 `backend/Dockerfile` 基础镜像换为 `python:3.11-slim`（方案 B），`auto_device()` 会自动回退 CPU。

## 二、环境变量说明

| 变量 | 作用 | 获取方式 |
| --- | --- | --- |
| `MYSQL_ROOT_PASSWORD` | MySQL root 密码（mysql 服务与 backend 连接串共用） | 自定义 |
| `JWT_SECRET` | JWT 签名密钥 | 自定义随机串 |
| `DASHSCOPE_API_KEY` | 通义千问 qwen-plus Key（主模型） | 阿里云百炼控制台 |
| `QWEN_FLASH_API_KEY` | qwen-flash Key（备用模型降级） | aigc-api 聚合端点 |
| `VLM_API_KEY` | 智谱 GLM-4V Key（隐患识别 VLM） | 智谱开放平台 |
| `BGE_LARGE_PATH` | BGE 向量模型宿主目录 | 本地模型路径（只读挂载） |
| `BGE_RERANKER_PATH` | BGE 重排模型宿主目录 | 本地模型路径（只读挂载） |

> 根目录 `.env` 由 `docker compose --env-file .env` 显式加载；`.env` 已在 `.gitignore` 中，勿提交。

## 三、部署步骤

```powershell
# 0. 复制环境变量模板并填写真实密钥
Copy-Item .env.example .env

# 1. 准备 Milvus Lite 宿主目录（bind mount 必需；缺失时 Docker 会自动创建目录）
New-Item -ItemType Directory -Path backend\milvus_data.db -Force

# 2. 确认容器内 GPU 可用
docker run --rm --gpus all nvidia/cuda:12.8.1-base-ubuntu22.04 nvidia-smi

# 3. 构建（首次较慢，torch cu128 约数 GB）
docker compose --env-file .env -f docker/docker-compose.yml build

# 4. 启动
docker compose --env-file .env -f docker/docker-compose.yml up -d

# 5. 状态与日志
docker compose -f docker/docker-compose.yml ps
docker compose -f docker/docker-compose.yml logs -f backend

# 6.（可选）重建知识库索引
docker compose -f docker/docker-compose.yml exec backend python -m app.rag.knowledge_loader --rebuild
```

**首次启动时序**：mysql 容器执行 `database/schema.sql` 建表 + `init_data.sql` 种子数据（仅空数据卷首启）→ backend 入口脚本检测 `alembic_version` 不存在时 `stamp head` 再 `upgrade head`（幂等）→ 加载 BGE 模型（1-2 分钟）→ healthcheck 通过。

## 四、数据备份

```powershell
# MySQL 备份（定时任务建议 crontab 每日执行）
docker exec shudao-mysql mysqldump -uroot -p$MYSQL_ROOT_PASSWORD shudao_safety > backup_$(Get-Date -Format yyyyMMdd).sql

# Milvus Lite（知识库索引，单目录，直接复制即可）
Copy-Item backend\milvus_data.db backup\ -Recurse
```

恢复：`docker exec -i shudao-mysql mysql -uroot -p$MYSQL_ROOT_PASSWORD shudao_safety < backup.sql`

## 五、故障排查

| 现象 | 可能原因 | 排查 |
| --- | --- | --- |
| 容器内 `nvidia-smi` 失败 | Docker Desktop 未开 WSL2/GPU，或缺 nvidia-container-toolkit | Docker Desktop → Settings → Resources → WSL Integration；`sudo apt install nvidia-container-toolkit` |
| `--gpus all` 报 "could not select device driver" | 驱动过低或 toolkit 未装 | `nvidia-smi` 检查驱动 ≥550 |
| backend 日志 CUDA 不可用 | deploy 块缺失/被忽略 | `docker compose config` 确认 `deploy.resources` 存在 |
| Milvus 无法打开 | milvus_data.db 宿主路径缺失或权限不足（挂载目录必须存在） | `New-Item -ItemType Directory -Path backend\milvus_data.db -Force` 后重启 backend |
| AI 对话无流式输出 | Nginx 缓冲 SSE | 检查 frontend/nginx.conf 的 `proxy_buffering off` |
| Alembic 迁移失败 | 连接串未生效 | `docker compose logs backend` 看 DATABASE_URL |
| 模型加载超时 | 首次加载 BGE | healthcheck `start_period` 60s，观察 logs |
| torch 安装失败 | cu128 索引未生效 | 确认 Dockerfile `--extra-index-url` 与 requirements 匹配 |
| 上传图片 404 | /uploads 未代理 | 检查 frontend/nginx.conf 的 /uploads location |

## 六、常用命令

```powershell
# 停止（保留数据卷）
docker compose -f docker/docker-compose.yml down

# 停止并清除数据卷（⚠️ 删除全部业务数据）
docker compose -f docker/docker-compose.yml down -v

# 重建单个服务
docker compose -f docker/docker-compose.yml build backend
docker compose -f docker/docker-compose.yml up -d backend

# 进入容器
docker compose -f docker/docker-compose.yml exec backend bash
```
