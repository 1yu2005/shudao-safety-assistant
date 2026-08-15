#!/bin/sh
# ============================================================
# backend 容器入口脚本：Alembic 幂等迁移 + 启动 uvicorn
#
# 背景：MySQL 首次启动（空数据卷）会执行 docker-entrypoint-initdb.d 的
# schema.sql 建全表（与迁移链的表集合一致）。此时 alembic_version 不存在，
# 若直接 alembic upgrade head 会因 CREATE TABLE 已存在而失败（容器重启死循环）。
# 因此：alembic_version 不存在时先 stamp head 标记版本，再 upgrade（无待执行变更）。
# 数据卷持久化后（alembic_version 存在）：正常 upgrade 应用后续新增迁移。
# ============================================================
set -e

if python3 -c "
from sqlalchemy import create_engine, inspect
from app.core.config import settings
e = create_engine(settings.DATABASE_URL_SYNC)
print(inspect(e).has_table('alembic_version'))
e.dispose()
" | grep -q True; then
    echo "[entrypoint] alembic_version 已存在，直接执行迁移"
    alembic upgrade head
else
    echo "[entrypoint] 首次启动（schema.sql 已建表），stamp 后执行迁移"
    alembic stamp head
    alembic upgrade head
fi

echo "[entrypoint] 启动 uvicorn..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
