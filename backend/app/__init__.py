"""app 包：蜀道安全助手后端应用根包。

各子模块职责：
- api/     ：HTTP 路由层（api/v1 下按模块组织接口）
- core/    ：基础设施（配置 / 数据库 / Redis / 安全 / 统一响应 / 依赖注入）
- models/  ：SQLAlchemy ORM 模型
- schemas/ ：Pydantic 请求/响应校验模型
- services/：业务逻辑层（Day 3 起填充）
- rag/     ：RAG 检索引擎（Day 4 起填充）
"""
