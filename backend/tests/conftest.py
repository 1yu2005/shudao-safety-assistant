"""pytest 共享夹具与配置（G3 测试基线）。

设计说明：
- 纯单元测试（认证哈希/JWT schema、隐患状态机、权限、PPT 状态机）使用 FakeDB
  替身与 asyncio.run 包装，不依赖真实数据库 / FastAPI app，也不依赖本文件。
- 本文件提供的 client / db_session 夹具供后续集成测试使用，仅在夹具被请求时
  才懒导入 fastapi/httpx/sqlalchemy；本地缺依赖时不影响纯单元测试的收集与运行。
"""
import pytest


@pytest.fixture
def client():
    """httpx.AsyncClient 集成测试客户端（懒导入，需 fastapi/httpx）。

    用法（异步测试中）：
        async with client as c:
            resp = await c.get("/auth/me")
    """
    pytest.importorskip("httpx")
    pytest.importorskip("fastapi")

    from httpx import ASGITransport, AsyncClient

    from app.main import app

    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def db_session():
    """测试数据库会话占位（集成测试用）。

    生产实现建议：测试容器或 SQLite 内存库，独立于生产数据库，每个测试事务回滚
    以隔离数据。当前纯单元测试用 FakeDB，不依赖本夹具。
    """
    pytest.importorskip("sqlalchemy")
    # TODO(G3/I1)：接入测试数据库（测试容器 / SQLite 内存库）
    return None
