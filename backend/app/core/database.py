"""异步数据库引擎 — SQLAlchemy 2.0 async + asyncmy 驱动。"""

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

# 异步引擎：池大小/最大溢出来自配置（F9），DEBUG 开启时打印 SQL（来自 .env）
engine = create_async_engine(
    settings.DATABASE_URL,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    echo=settings.DEBUG,
)

# 会话工厂：expire_on_commit=False 使 commit 后对象属性仍可访问
async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的声明式基类。"""
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI Depends 依赖注入：每次请求创建独立会话，请求结束自动关闭。
    async with 退出时自动调用 session.__aexit__（含 close），无需手动 finally。"""
    async with async_session() as session:
        yield session


async def init_db():
    """应用启动时初始化数据库连接（仅验证连接可用）。"""
    async with engine.begin():
        pass  # 连接测试


async def close_db():
    """应用关闭时释放连接池。"""
    await engine.dispose()


__all__ = ["Base", "engine", "async_session", "get_db", "init_db", "close_db"]
