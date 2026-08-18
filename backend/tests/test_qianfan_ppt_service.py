"""百度千帆 AI PPT 服务单元测试（PPT 工坊主引擎）。

覆盖：
1. outline_to_markdown：JSON 大纲 → markdown 转换（含占位标题过滤、非法输入）
2. is_configured：Key 未配置时不启用百度引擎
3. 每日免费额度：get_daily_quota / consume_quota（FakeRedis 替代真实连接）
4. SSE 流式解析：正常 is_end、流提前结束、HTTP 错误、is_end 缺 ppt_url
5. download_ppt：外链下载落盘（tmp_path）

依赖 httpx/redis.asyncio/pydantic_settings（均为项目必装依赖），缺依赖时整组 skip。
异步调用用 asyncio.run 包装，不依赖 pytest-asyncio 插件。
"""
import asyncio
import os

import httpx
import pytest

for _mod in ("httpx", "redis", "pydantic_settings"):
    pytest.importorskip(_mod)

from app.core.config import settings
from app.core.response import BizException
from app.services.qianfan_ppt_service import QianfanPPTService


def _run(coro):
    return asyncio.run(coro)


# ---------- FakeRedis（替代真实 Redis 做额度计数） ----------

class FakeRedis:
    def __init__(self):
        self._data: dict[str, str] = {}

    async def get(self, key):
        return self._data.get(key)

    async def incr(self, key):
        val = int(self._data.get(key, 0)) + 1
        self._data[key] = str(val)
        return val

    async def expire(self, key, ttl):
        return True


def _patch_redis(monkeypatch, fake: FakeRedis):
    monkeypatch.setattr("app.services.qianfan_ppt_service.get_redis", lambda: fake)


# ---------- SSE 流 Fake（模拟 generate_ppt_by_outline 响应） ----------

class FakeStreamResp:
    def __init__(self, lines, http_status=200):
        self._lines = lines
        self._http_status = http_status

    def raise_for_status(self):
        if self._http_status >= 400:
            raise httpx.HTTPStatusError(
                "fake error", request=None, response=None
            )

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class FakeStreamCtx:
    def __init__(self, resp):
        self._resp = resp

    async def __aenter__(self):
        return self._resp

    async def __aexit__(self, *exc):
        return False


class FakeStreamClient:
    def __init__(self, lines, http_status=200):
        self._lines = lines
        self._http_status = http_status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def stream(self, method, url, **kwargs):
        return FakeStreamCtx(FakeStreamResp(self._lines, self._http_status))


# ---------- download_ppt Fake ----------

class FakeDownloadResp:
    def __init__(self, content: bytes):
        self.content = content

    def raise_for_status(self):
        pass


class FakeDownloadClient:
    def __init__(self, content: bytes = b"fake-pptx-bytes"):
        self._content = content

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url):
        return FakeDownloadResp(self._content)


# ========== 1. outline_to_markdown ==========

def test_outline_to_markdown_basic():
    outline = {
        "title": "高处作业安全",
        "slides": [
            {"index": 1, "title": "引言", "layout": "title"},
            {"index": 2, "title": "防护措施", "layout": "content"},
        ],
    }
    md = QianfanPPTService.outline_to_markdown(outline)
    assert md == "# 高处作业安全\n\n* 引言\n* 防护措施"


def test_outline_to_markdown_filters_placeholder():
    # 编辑器中未填写的"新页面"占位标题应被过滤
    outline = {
        "title": "主题",
        "slides": [
            {"index": 1, "title": "新页面", "layout": "content"},
            {"index": 2, "title": "真实标题", "layout": "content"},
        ],
    }
    md = QianfanPPTService.outline_to_markdown(outline)
    assert "* 真实标题" in md
    assert "新页面" not in md


def test_outline_to_markdown_invalid_input():
    with pytest.raises(BizException) as exc:
        QianfanPPTService.outline_to_markdown(None)
    assert exc.value.code == 3003


# ========== 2. is_configured ==========

def test_is_configured(monkeypatch):
    monkeypatch.setattr(settings, "QIANFAN_PPT_API_KEY", "")
    assert QianfanPPTService().is_configured() is False

    monkeypatch.setattr(settings, "QIANFAN_PPT_API_KEY", "bce-v3/test")
    assert QianfanPPTService().is_configured() is True


# ========== 3. 每日免费额度 ==========

def test_get_daily_quota_empty(monkeypatch):
    _patch_redis(monkeypatch, FakeRedis())
    used, limit = _run(QianfanPPTService().get_daily_quota())
    assert used == 0
    assert limit == settings.QIANFAN_PPT_DAILY_LIMIT


def test_consume_quota_up_to_limit(monkeypatch):
    fake = FakeRedis()
    _patch_redis(monkeypatch, fake)
    monkeypatch.setattr(settings, "QIANFAN_PPT_DAILY_LIMIT", 2)
    svc = QianfanPPTService()

    assert _run(svc.consume_quota()) is True
    assert _run(svc.consume_quota()) is True
    # 第 3 次超限：仍计数但返回 False（调度层据此走本地引擎）
    assert _run(svc.consume_quota()) is False

    used, limit = _run(svc.get_daily_quota())
    assert used == 3
    assert limit == 2


# ========== 4. SSE 流式解析 ==========

def _fake_http(monkeypatch, fake_client):
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: fake_client)


def test_generate_success(monkeypatch):
    lines = [
        'data: {"status": "正在生成大纲..."}',
        'data: {"status": "正在生成内容..."}',
        'data: {"status": "PPT导出结束", "show_msg": "PPT导出成功", "is_end": true, "data": {"ppt_url": "https://aippt.bj.bcebos.com/xx.pptx"}}',
    ]
    _fake_http(monkeypatch, FakeStreamClient(lines))

    progress_log: list[tuple[int, str]] = []
    svc = QianfanPPTService()
    url = _run(svc.generate(
        "# 标题\n* 页1", query="标题", title="标题",
        progress_cb=lambda p, d: progress_log.append((p, d)),
    ))
    assert url == "https://aippt.bj.bcebos.com/xx.pptx"
    # 中间状态已回调进度
    assert len(progress_log) >= 2


def test_generate_stream_end_without_is_end(monkeypatch):
    # 流正常结束但始终未收到 is_end → 视为失败
    lines = ['data: {"status": "正在生成内容..."}']
    _fake_http(monkeypatch, FakeStreamClient(lines))

    with pytest.raises(BizException) as exc:
        _run(QianfanPPTService().generate("# 标题", "标题", "标题", lambda p, d: None))
    assert exc.value.code == 3001


def test_generate_http_error(monkeypatch):
    _fake_http(monkeypatch, FakeStreamClient([], http_status=401))
    with pytest.raises(httpx.HTTPStatusError):
        _run(QianfanPPTService().generate("# 标题", "标题", "标题", lambda p, d: None))


def test_generate_is_end_without_ppt_url(monkeypatch):
    lines = ['data: {"status": "结束", "is_end": true, "data": {}}']
    _fake_http(monkeypatch, FakeStreamClient(lines))
    with pytest.raises(BizException) as exc:
        _run(QianfanPPTService().generate("# 标题", "标题", "标题", lambda p, d: None))
    assert exc.value.code == 3001


def test_generate_errno_error(monkeypatch):
    # 百度返回 errno != 0 的错误帧（如 5820001 生成失败）→ 立即抛异常并带出 error 信息，
    # 而不是忽略错误帧直到 is_end 才误报"未返回下载地址"
    lines = [
        'data: {"status": "PPT生成中", "errno": 0}',
        'data: {"errno": 5820001, "error": "生成失败", "is_end": true}',
    ]
    _fake_http(monkeypatch, FakeStreamClient(lines))
    with pytest.raises(BizException) as exc:
        _run(QianfanPPTService().generate("# 标题", "标题", "标题", lambda p, d: None))
    assert exc.value.code == 3001
    assert "5820001" in str(exc.value.message) or "生成失败" in str(exc.value.message)


def test_generate_status_failed(monkeypatch):
    # status 显式含"失败"（如"PPT导出失败"）→ 立即报错，不等 is_end
    lines = ['data: {"status": "PPT导出失败", "errno": 0}']
    _fake_http(monkeypatch, FakeStreamClient(lines))
    with pytest.raises(BizException) as exc:
        _run(QianfanPPTService().generate("# 标题", "标题", "标题", lambda p, d: None))
    assert exc.value.code == 3001
    assert "PPT导出失败" in str(exc.value.message)


# ========== 5. download_ppt ==========

def test_download_ppt(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "PPT_OUTPUT_DIR", str(tmp_path))
    _fake_http(monkeypatch, FakeDownloadClient(content=b"pptx-bytes"))

    path = _run(QianfanPPTService().download_ppt(
        "https://aippt.bj.bcebos.com/xx.pptx", project_id=7, user_id=3
    ))
    # 路径与本地引擎一致：{PPT_OUTPUT_DIR}/{user_id}/{project_id}.pptx
    assert path.endswith(os.path.join("3", "7.pptx"))
    assert os.path.exists(path)
    with open(path, "rb") as f:
        assert f.read() == b"pptx-bytes"
