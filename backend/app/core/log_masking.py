"""日志脱敏工具（H1）— 对敏感字段做掩码/哈希处理。

适用范围：隐患数据全链路（上报/派单/整改/验收）中记录到日志的
敏感字段——具体位置（location）、责任人电话（phone）、邮箱（email）等。
接入方式：main.py 中 loguru patcher 全局过滤 + 业务日志写日志前显式调用。
"""

import hashlib
import re

# ---------- 掩码工具函数（供 SENSITIVE_PATTERNS 中的 lambda 引用） ----------

def mask_phone(phone: str) -> str:
    """手机号脱敏：138****5678；非 11 位手机号直接打码。"""
    if len(phone) != 11:
        return "***"
    return phone[:3] + "****" + phone[-4:]


def mask_email(email: str) -> str:
    """邮箱脱敏：abc***@example.com。"""
    local, _, domain = email.partition("@")
    head = local[:2] if len(local) > 2 else local
    return head + "***@" + domain


def mask_text(text: str, keep_head: int = 2) -> str:
    """通用文本脱敏：保留前 N 字，其余打码。"""
    if len(text) <= keep_head:
        return "*" * len(text)
    return text[:keep_head] + "*" * (len(text) - keep_head)


# ---------- 敏感字段正则 + 替换规则（可扩展） ----------
# 匹配「字段名:值」/「字段名=值」形式，对值做掩码处理；
# location 为中文/多段文本时保留前 2 字打码。
SENSITIVE_PATTERNS = [
    (re.compile(r'(location\s*[:=]\s*)([^,，;\s]+)'), lambda m: m.group(1) + mask_text(m.group(2))),
    (re.compile(r'(phone\s*[:=]\s*)(1\d{10})'), lambda m: m.group(1) + mask_phone(m.group(2))),
    (re.compile(r'(email\s*[:=]\s*)([\w.+-]+@[\w-]+\.[\w.]+)'), lambda m: m.group(1) + mask_email(m.group(2))),
]


def mask_sensitive_fields(message: str) -> str:
    """对日志消息中的敏感字段整体脱敏；无敏感字段时原样返回。"""
    if not message:
        return message
    for pattern, replacer in SENSITIVE_PATTERNS:
        message = pattern.sub(replacer, message)
    return message


def hash_sensitive(value: str) -> str:
    """不可逆哈希（审计关联用）：保留关联性但不暴露原文。"""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
