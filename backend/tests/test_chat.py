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


# ===== 天气增强（问题2：通用对话与规划方案天气一致性） =====

def test_weather_intent_detection():
    import app.api.chat as chat_mod
    assert chat_mod._weather_intent("武功山明天天气怎么样") is True
    assert chat_mod._weather_intent("那边会下雨吗") is True
    assert chat_mod._weather_intent("推荐一条路线") is False


def test_detect_location():
    import app.api.chat as chat_mod
    assert chat_mod._detect_location("国庆去武功山徒步") == "武功山"
    assert chat_mod._detect_location("罗布泊怎么样") is None  # 不在坐标表
    assert chat_mod._detect_location("随便聊聊") is None


async def test_weather_context_injected(monkeypatch):
    """问已知地点天气 → 注入实时天气数据到 system prompt，AI 不再说拿不到"""
    import app.api.chat as chat_mod

    fake_weather = {
        "daily": [{
            "date": "2026-12-05", "temp_max_c": 20.0, "temp_min_c": 8.0,
            "precip_prob": 10, "wind_max_kmh": 12.0, "weather_code": 1,
            "weather_desc": "晴", "is_severe": False, "is_caution": False,
        }],
        "summary": "晴",
        "has_severe": False, "has_caution": False,
    }

    async def _fake_fetch(lat, lng, days=5, start_date=None):
        return fake_weather

    import app.services.weather_service as wmod
    monkeypatch.setattr(wmod, "fetch_weather", _fake_fetch)

    ctx = await chat_mod._weather_context("武功山明天天气怎么样")
    assert "实时天气数据" in ctx
    assert "武功山" in ctx
    assert "晴" in ctx
    # 非天气意图 → 不注入
    assert await chat_mod._weather_context("推荐一条路线") == ""


async def test_weather_context_no_location():
    import app.api.chat as chat_mod
    # 有天气意图但无已知地点 → 空（让 AI 询问地点）
    assert await chat_mod._weather_context("明天天气怎么样") == ""


async def test_chat_endpoint_injects_weather(client, auth_headers, monkeypatch):
    """端到端：天气询问时 system prompt 含实时数据"""
    import app.api.chat as chat_mod
    import app.services.weather_service as wmod

    captured = {}

    class _CaptureLLM:
        async def think(self, **kwargs):
            captured.update(kwargs)
            return {"success": True, "content": "明天武功山晴，8~20°C"}

    monkeypatch.setattr(chat_mod, "get_llm_service", lambda: _CaptureLLM())

    async def _fake_fetch(lat, lng, days=5, start_date=None):
        return {
            "daily": [{"date": "2026-12-05", "temp_max_c": 20.0, "temp_min_c": 8.0,
                       "precip_prob": 10, "wind_max_kmh": 12.0, "weather_code": 1,
                       "weather_desc": "晴", "is_severe": False, "is_caution": False}],
            "summary": "晴", "has_severe": False, "has_caution": False,
        }
    monkeypatch.setattr(wmod, "fetch_weather", _fake_fetch)

    r = await client.post("/api/chat", headers=auth_headers["headers"],
                          json={"message": "武功山明天天气怎么样"})
    assert r.status_code == 200
    assert "实时天气数据" in captured["system_prompt"]
    assert "8~20" in captured["system_prompt"]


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
