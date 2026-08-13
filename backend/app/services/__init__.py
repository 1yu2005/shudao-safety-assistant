"""services 包：业务逻辑层。

分层规则：api/v1 调用 services，services 调用 models（ORM）。
本层禁止访问 Request/Response 对象，保持纯业务逻辑，Day 3 起填充。
"""
