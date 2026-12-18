"""pytest 根配置：确保 `import app.*` 在任意工作目录下都能解析。

CI 中以 `pytest tests` 方式运行时，pytest 的 prepend 导入模式只会把
`backend/tests` 加入 sys.path，`backend` 本身不在路径中，导致
`ModuleNotFoundError: No module named 'app'`。此处显式把 backend 根目录
注入 sys.path，使本地与 CI 行为一致。
"""

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
