"""api 包：HTTP 路由层。

约束：路由层只做参数接收、依赖注入与响应返回，禁止直接写 SQL/ORM 查询；
业务逻辑下沉到 services 层，数据校验使用 schemas。
"""
