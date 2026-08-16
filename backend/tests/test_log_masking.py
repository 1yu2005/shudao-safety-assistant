"""H1 日志脱敏工具单元测试。"""

from app.core.log_masking import (
    hash_sensitive,
    mask_email,
    mask_phone,
    mask_sensitive_fields,
    mask_text,
)


def test_mask_phone():
    assert mask_phone("13812345678") == "138****5678"
    assert mask_phone("123") == "***"


def test_mask_email():
    assert mask_email("abc@example.com") == "ab***@example.com"
    assert mask_email("a@example.com") == "a***@example.com"


def test_mask_text():
    assert mask_text("蜀道高速C标段3号塔吊") == "蜀道*********"
    assert mask_text("短期") == "**"


def test_mask_sensitive_fields():
    msg = "location=蜀道高速C标段3号塔吊, phone=13812345678, email=abc@example.com"
    masked = mask_sensitive_fields(msg)
    assert "13812345678" not in masked
    assert "138****5678" in masked
    assert "abc@example.com" not in masked
    assert "蜀道" in masked  # location 保留前 2 字
    assert "3号塔吊" not in masked


def test_mask_sensitive_fields_no_match():
    msg = "创建隐患成功，hazard_id=12"
    assert mask_sensitive_fields(msg) == msg


def test_mask_sensitive_fields_empty():
    assert mask_sensitive_fields("") == ""
    assert mask_sensitive_fields(None) is None


def test_hash_sensitive():
    h1 = hash_sensitive("13812345678")
    h2 = hash_sensitive("13812345678")
    assert h1 == h2  # 同一值哈希一致，可关联审计
    assert len(h1) == 16
    assert hash_sensitive("13812345678") != hash_sensitive("13800000000")
