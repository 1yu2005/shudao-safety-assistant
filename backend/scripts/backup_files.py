"""文件备份脚本（F11 自动化备份）— 上传目录 + PPT 输出 + 知识库源文件。

将业务文件目录打包为 tar.gz 快照，输出到 BACKUP_DIR/files/（默认 backups/）：
    backups/files/files_yyyyMMdd_HHmmss.tar.gz

用法（在 backend/ 目录执行）：
    python -m scripts.backup_files --keep 14

备份范围（可配置，均相对项目根目录）：
- UPLOAD_DIR：隐患图片 / 识别结果 / 头像（uploads/）
- PPT_OUTPUT_DIR：生成的 PPT 产物（output/ppt/）
- PPT_TEMPLATE_DIR：模板目录含内置映射与管理员上传模板（templates/ppt/）

注意：知识库向量库（Milvus）与数据库另行备份；本脚本仅覆盖业务文件。
"""
import os
import sys
import tarfile
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.config import settings  # noqa: E402

# 参与备份的目录（相对项目根目录）；不存在的目录自动跳过
BACKUP_TARGETS = [
    settings.UPLOAD_DIR,
    settings.PPT_OUTPUT_DIR,
    settings.PPT_TEMPLATE_DIR,
]


def backup_files(keep: int) -> str:
    """打包业务文件目录为 tar.gz，返回备份文件路径。"""
    backup_dir = os.path.join(settings.BACKUP_DIR, "files")
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_path = os.path.join(backup_dir, f"files_{stamp}.tar.gz")

    with tarfile.open(archive_path, "w:gz") as tar:
        for target in BACKUP_TARGETS:
            if not os.path.isdir(target):
                print(f"  跳过不存在目录：{target}")
                continue
            # arcname 保留完整相对路径（如 output/ppt、templates/ppt），
            # 若只取末段会把两个不同目录折叠成同名，导致备份内容互相覆盖。
            tar.add(target, arcname=target.replace("\\", "/"))

    # 清理过期备份
    files = sorted(
        (os.path.join(backup_dir, f) for f in os.listdir(backup_dir) if f.endswith(".tar.gz")),
        reverse=True,
    )
    for old in files[keep:]:
        os.remove(old)
        print(f"  清理过期备份：{old}")

    return archive_path


def main() -> None:
    keep = 14
    if "--keep" in sys.argv:
        try:
            keep = int(sys.argv[sys.argv.index("--keep") + 1])
        except (IndexError, ValueError):
            pass
    path = backup_files(keep)
    print(f"文件备份完成：{path}（{os.path.getsize(path)} 字节）")


if __name__ == "__main__":
    main()
