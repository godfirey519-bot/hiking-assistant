"""联网搜索服务测试：DDG 成功/去重/异常降级（mock ddgs 与 httpx）"""
import sys
import types

import pytest

from app.services import search_service as mod


class _FakeDDGS:
    def __init__(self, results=None, raise_exc=None):
        self._results = results or []
        self._raise = raise_exc

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def text(self, query, max_results=6):
        if self._raise:
            raise self._raise
        return self._results


def _install_ddgs(monkeypatch, fake):
    fake_mod = types.SimpleNamespace(DDGS=lambda: fake)
    monkeypatch.setitem(sys.modules, "ddgs", fake_mod)


async def test_search_success_and_dedup(monkeypatch):
    results = [
        {"title": "路线A", "body": "说明A", "href": "http://a"},
        {"title": "路线A重复", "body": "说明A2", "href": "http://a"},  # href 重复应去重
        {"title": "路线B", "body": "说明B", "href": "http://b"},
    ]
    _install_ddgs(monkeypatch, _FakeDDGS(results=results))
    out = await mod.search_route_info("测试路线")
    assert len(out) == 2
    assert out[0]["href"] == "http://a"
    assert out[1]["href"] == "http://b"
    assert all({"title", "body", "href"} <= set(r) for r in out)


async def test_search_limits_to_8(monkeypatch):
    results = [{"title": f"t{i}", "body": "b", "href": f"http://x{i}"} for i in range(20)]
    _install_ddgs(monkeypatch, _FakeDDGS(results=results))
    out = await mod.search_route_info("多结果路线")
    assert len(out) == 8


async def test_search_ddg_exception_falls_back(monkeypatch):
    """DDG 抛异常 → 走备用搜索（mock httpx 返回 Bing HTML）"""
    _install_ddgs(monkeypatch, _FakeDDGS(raise_exc=RuntimeError("ddg blocked")))

    html = '<h2>武功山徒步攻略</h2><p class="b_lineclamp1">详细介绍...</p>'

    class _Resp:
        status_code = 200
        text = html

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, *a, **k):
            return _Resp()

    monkeypatch.setattr(mod.httpx, "AsyncClient", _Client)
    out = await mod.search_route_info("武功山")
    # 备用搜索解析出至少一条
    assert len(out) >= 1
    assert "武功山" in out[0]["title"]


async def test_search_total_failure_returns_empty(monkeypatch):
    """ddgs 模块导入失败（模拟未安装）→ 返回空列表"""
    monkeypatch.setitem(sys.modules, "ddgs", None)
    out = await mod.search_route_info("任意路线")
    assert out == []
