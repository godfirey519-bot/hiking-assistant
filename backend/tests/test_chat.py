"""通用对话 API 测试：正常/兜底/历史/校验/鉴权（mock LLM）"""
import pytest


class _FakeLLM:
    def __init__(self, result):
        self._result = result

    async def think(self, **kwargs):
        return self._result


def _patch_llm(monkeypatch, result):
    import app.api.chat as chat_mod
    monkeypatch.setattr(chat_mod, "get_llm_service", lambda: _FakeLLM(result))


async def test_chat_success(client, auth_headers, monkeypatch):
    _patch_llm(monkeypatch, {"success": True, "content": "  你好，我是徒步助手  "})
    r = await client.post("/api/chat", headers=auth_headers["headers"], json={"message": "你好"})
    assert r.status_code == 200
    assert r.json()["reply"] == "你好，我是徒步助手"  # 已 strip


async def test_chat_empty_message(client, auth_headers):
    r = await client.post("/api/chat", headers=auth_headers["headers"], json={"message": "   "})
    assert r.status_code == 400


async def test_chat_llm_failure_fallback(client, auth_headers, monkeypatch):
    _patch_llm(monkeypatch, {"success": False, "error": "no key"})
    r = await client.post("/api/chat", headers=auth_headers["headers"], json={"message": "推荐路线"})
    assert r.status_code == 200
    assert "抱歉" in r.json()["reply"] or "无法回复" in r.json()["reply"]


async def test_chat_with_history(client, auth_headers, monkeypatch):
    captured = {}

    class _CaptureLLM:
        async def think(self, **kwargs):
            captured.update(kwargs)
            return {"success": True, "content": "好的"}

    import app.api.chat as chat_mod
    monkeypatch.setattr(chat_mod, "get_llm_service", lambda: _CaptureLLM())
    r = await client.post("/api/chat", headers=auth_headers["headers"], json={
        "message": "继续说说",
        "history": [
            {"role": "user", "content": "推荐一条路线"},
            {"role": "assistant", "content": "可以试试武功山"},
        ],
    })
    assert r.status_code == 200
    # 历史被并入 user_message，且系统提示含知识库路线
    assert "推荐一条路线" in captured["user_message"]
    assert "知识库路线" in captured["system_prompt"]
    assert "武功山" in captured["system_prompt"]


async def test_chat_requires_auth(client):
    assert (await client.post("/api/chat", json={"message": "hi"})).status_code == 401
