"""数据库备份脚本（F11 自动化备份）— MySQL 版本。

基于 mysqldump 做逻辑备份，输出到 BACKUP_DIR（默认 backups/，相对项目根目录）：
    backups/db/yyyyMMdd_HHmmss.sql.gz

用法（在 backend/ 目录执行）：
    python -m scripts.backup_database                # 全量备份（gzip 压缩）
    python -m scripts.backup_database --keep 14      # 仅保留最近 14 份，其余删除

依赖环境变量（.env，与后端共用）：
    DATABASE_URL_SYNC（同步连接串，pymysql 驱动格式），解析出 host/port/user/pass/db

说明：
- mysqldump 需在 PATH 中（Docker 镜像内置；本机 MySQL 8 安装自带）
- 密码通过 --password= 传参（进程内可见，本脚本仅在本机/内网定时任务场景使用）
- 还原示例：gunzip < backups/db/xxx.sql.gz | mysql -h<host> -u<user> -p<db>
"""
import gzip
import os
import shutil
import subprocess
import sys
from datetime import datetime
from urllib.parse import urlparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.config import settings  # noqa: E402


def _parse_db_url(url: str) -> dict:
    """解析同步连接串 mysql+pymysql://user:pass@host:port/db。"""
    parsed = urlparse(url)
    return {
        "host": parsed.hostname or "localhost",
        "port": parsed.port or 3306,
        "user": parsed.username or "root",
        "password": parsed.password or "",
        "db": (parsed.path or "").lstrip("/"),
    }


def _mysql_path() -> str:
    """定位 mysqldump（Windows 常见安装目录兼容）。"""
    exe = shutil.which("mysqldump")
    if exe:
        return exe
    # Windows MySQL 8 默认安装路径兜底
    candidates = [
        r"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe",
        r"C:\Program Files\MySQL\MySQL Server 8.4\bin\mysqldump.exe",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    raise RuntimeError("未找到 mysqldump，请安装 MySQL 客户端或将其加入 PATH")


def backup_database(keep: int) -> str:
    """执行一次全量备份，返回备份文件路径。"""
    info = _parse_db_url(settings.DATABASE_URL_SYNC or settings.DATABASE_URL)
    if not info["db"]:
        raise RuntimeError("无法从 DATABASE_URL 解析数据库名")

    backup_dir = os.path.join(settings.BACKUP_DIR, "db")
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dump_path = os.path.join(backup_dir, f"{info['db']}_{stamp}.sql.gz")

    # mysqldump 输出原始 SQL → 流式写入 gzip 压缩（避免先写临时大文件）。
    # 注意：不能把 GzipFile 直接传给 subprocess.stdout——其 fileno() 指向底层
    # 原始 fd，会导致 mysqldump 绕过 gzip 把明文写进 .gz 文件。
    mysqldump = _mysql_path()
    dump_cmd = [
        mysqldump,
        "--single-transaction",   # InnoDB 一致性快照，不锁表
        "--routines", "--triggers", "--default-character-set=utf8mb4",
        "-h", info["host"], "-P", str(info["port"]),
        "-u", info["user"],
    ]
    if info["password"]:
        dump_cmd += ["--password=" + info["password"]]
    dump_cmd.append(info["db"])

    proc = subprocess.Popen(dump_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with gzip.open(dump_path, "wb") as gz_f:
        shutil.copyfileobj(proc.stdout, gz_f)
    _, stderr = proc.communicate()
    if proc.returncode != 0:
        # 失败时删除半成品文件，避免留下损坏备份
        if os.path.exists(dump_path):
            os.remove(dump_path)
        raise RuntimeError(f"mysqldump 失败: {stderr.decode(errors='ignore')[:500]}")

    _prune(backup_dir, keep)
    return dump_path


def _prune(backup_dir: str, keep: int) -> None:
    """仅保留最近 keep 份备份文件，删除更早的（按文件名时间戳排序）。"""
    files = sorted(
        (os.path.join(backup_dir, f) for f in os.listdir(backup_dir) if f.endswith(".sql.gz")),
        reverse=True,
    )
    for old in files[keep:]:
        os.remove(old)
        print(f"  清理过期备份：{old}")


def main() -> None:
    keep = 14
    if "--keep" in sys.argv:
        try:
            keep = int(sys.argv[sys.argv.index("--keep") + 1])
        except (IndexError, ValueError):
            pass
    path = backup_database(keep)
    print(f"数据库备份完成：{path}（{os.path.getsize(path)} 字节）")


if __name__ == "__main__":
    main()
