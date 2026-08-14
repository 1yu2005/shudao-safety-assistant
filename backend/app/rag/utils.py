"""RAG 模块公共工具函数。"""

import torch


def auto_device() -> str:
    """自动探测推理设备：有 CUDA 用 GPU，否则退回 CPU。"""
    return "cuda" if torch.cuda.is_available() else "cpu"
