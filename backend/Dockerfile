# ============================================================
# 蜀道安全助手 - backend 镜像（GPU 方案 A，本机采用）
# CUDA 12.8 运行时 + Ubuntu 24.04（自带 python3.12，与本地 venv 一致）
# torch 走 PyTorch cu128 索引，与 requirements.txt 的 torch==2.11.0+cu128 精确匹配
#
# 无 GPU 服务器降级方案 B：基础镜像换 python:3.11-slim，删除下方
# apt 安装块中的 libgomp1 之外无需改动；auto_device() 自动回退 CPU。
# ============================================================
FROM nvidia/cuda:12.8.1-cudnn-runtime-ubuntu24.04

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv python3-pip python3-setuptools libgomp1 \
    && rm -rf /var/lib/apt/lists/*
# libgomp1：Milvus Lite / sentence-transformers 依赖的 OpenMP 库
# python3-setuptools：jieba（源码包）离线构建时需要

WORKDIR /app
ENV PYTHONUNBUFFERED=1

COPY requirements-lock.txt requirements.txt
COPY requirements-nvidia.txt requirements-nvidia.txt
# 使用 requirements-lock.txt（全量精确版本，避免 pip 解析死循环 ResolutionTooDeep）
# wheels/ 为离线预下载的 Linux wheel（含 torch cu128 三件套 + nvidia 条件依赖 + jieba 源码包）
COPY wheels /tmp/wheels
# 完全离线安装（--no-index + --find-links，不联网）
# --no-deps：绕开 torch 2.11 对 nvidia-nccl-cu12==2.28.9 等未发布版本的严格依赖，
#            改为通过 requirements-nvidia.txt 显式安装全部 nvidia 运行时 wheel（nccl 降级 2.27.7）
#            （基础镜像 nvidia/cuda:12.8.1-cudnn-runtime 仅提供 cudnn 本体，不含 libcusparseLt 等库）
# --no-build-isolation：jieba 源码包用系统 setuptools 构建
# --break-system-packages：Ubuntu 24.04 系统 Python 受 PEP 668 管控，直接装到系统环境
RUN pip install --break-system-packages --no-cache-dir \
    --no-index --find-links /tmp/wheels/linux \
    --no-deps --no-build-isolation \
    -r requirements.txt \
    -r requirements-nvidia.txt \
    && rm -rf /tmp/wheels

COPY . .
# Milvus Lite 以目录形态存储（含 LOCK/SQLite 文件）；compose 会 bind mount 宿主目录覆盖此路径
RUN mkdir -p /app/uploads /app/ppt_outputs /app/milvus_data.db \
    && chmod +x /app/docker-entrypoint.sh

EXPOSE 8000
# 入口脚本：先执行 Alembic 幂等迁移，再启动 uvicorn（见 docker-entrypoint.sh）
CMD ["sh", "/app/docker-entrypoint.sh"]
