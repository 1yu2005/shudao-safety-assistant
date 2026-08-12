"""异步 Redis 连接 — 基于 redis.asyncio。"""

import redis.asyncio as aioredis

from app.core.config import settings

redis_client: aioredis.Redis | None = None


async def init_redis():
    """应用启动时创建 Redis 连接池。"""
    global redis_client
    redis_client = aioredis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
    )
    await redis_client.ping()


async def close_redis():
    """应用关闭时释放 Redis 连接。"""
    global redis_client
    if redis_client:
        await redis_client.close()
        redis_client = None


def get_redis() -> aioredis.Redis:
    """获取 Redis 客户端实例，用于依赖注入。"""
    if redis_client is None:
        raise RuntimeError("Redis 未初始化，请先调用 init_redis()")
    return redis_client


__all__ = ["redis_client", "init_redis", "close_redis", "get_redis"]
