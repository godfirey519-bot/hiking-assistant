"""LLM 服务测试：可用性/模型/JSON 提取/截断修复/双 provider 调用（mock 客户端）"""
import json
import types

import pytest

from app.services import llm_service as mod
from app.services.llm_service import LLMService


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """屏蔽重试等待，避免测试变慢"""
    async def _noop(*a, **k):
        return None
    monkeypatch.setattr(mod.asyncio, "sleep", _noop)


def _make_service(provider="deepseek", deepseek_key="k", anthropic_key="k"):
    svc = LLMService.__new__(LLMService)  # 跳过 __init__ 的 settings 读取
    svc.provider = provider
    svc.deepseek_api_key = deepseek_key
    svc.deepseek_model = "deepseek-chat"
    svc.deepseek_base_url = "https://api.deepseek.com"
    svc.anthropic_api_key = anthropic_key
    svc.anthropic_model = "claude-test"
    svc.anthropic_base_url = "https://api.anthropic.com"
    svc._openai_client = None
    svc._anthropic_client = None
    return svc


# ===== 属性 =====

def test_available_and_model_deepseek():
    svc = _make_service("deepseek", deepseek_key="abc")
    assert svc.available is True
    assert svc.model == "deepseek-chat"


def test_available_false_without_key():
    svc = _make_service("deepseek", deepseek_key="")
    assert svc.available is False


def test_available_and_model_anthropic():
    svc = _make_service("anthropic", anthropic_key="xyz")
    assert svc.available is True
    assert svc.model == "claude-test"


# ===== think 前置校验 =====

async def test_think_no_key_returns_error():
    svc = _make_service("deepseek", deepseek_key="")
    r = await svc.think("sys", "user")
    assert r["success"] is False
    assert "未配置" in r["error"] or "API key" in r["error"]


async def test_think_unknown_provider():
    svc = _make_service("nope")
    r = await svc.think("sys", "user")
    assert r["success"] is False
    assert "未知" in r["error"]


# ===== JSON 提取（纯函数） =====

def test_extract_json_plain():
    svc = _make_service()
    assert svc._extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_markdown_block():
    svc = _make_service()
    text = "这是结果：\n```json\n{\"thinking\": \"x\", \"output\": {\"k\": 2}}\n```\n结束"
    assert svc._extract_json(text) == {"thinking": "x", "output": {"k": 2}}


def test_extract_json_surrounded_by_text():
    svc = _make_service()
    text = '前置说明 {"name": "武功山", "distance_km": 30} 后置'
    assert svc._extract_json(text)["name"] == "武功山"


def test_extract_json_truncated_repaired():
    svc = _make_service()
    # 缺少闭合括号的截断 JSON
    text = '{"name": "武功山", "segments": [{"day": 1'
    result = svc._extract_json(text)
    assert result is not None
    assert result["name"] == "武功山"


def test_extract_json_array():
    svc = _make_service()
    assert svc._extract_json('结果: [1, 2, 3]') == [1, 2, 3]


def test_extract_json_unparseable():
    svc = _make_service()
    assert svc._extract_json("完全没有 JSON 的文本") is None
    assert svc._extract_json("") is None


# ===== DeepSeek 调用（mock 客户端） =====

class _FakeUsage:
    prompt_tokens = 10
    completion_tokens = 20


class _FakeMessage:
    def __init__(self, content):
        self.content = content


class _FakeChoice:
    def __init__(self, content):
        self.message = _FakeMessage(content)


class _FakeResponse:
    def __init__(self, content):
        self.choices = [_FakeChoice(content)]
        self.usage = _FakeUsage()


def _install_fake_openai(svc, content):
    class _Completions:
        async def create(self, **kwargs):
            return _FakeResponse(content)

    class _Chat:
        completions = _Completions()

    class _Client:
        chat = _Chat()

    svc._openai_client = _Client()


async def test_deepseek_success_and_json_parse():
    svc = _make_service("deepseek")
    _install_fake_openai(svc, '{"thinking": "ok", "output": {"total": 3}}')
    r = await svc.think("sys", "user", output_format="json")
    assert r["success"] is True
    assert r["json"]["output"]["total"] == 3


async def test_deepseek_text_mode():
    svc = _make_service("deepseek")
    _install_fake_openai(svc, "纯文本回复")
    r = await svc.think("sys", "user", output_format="text")
    assert r["success"] is True
    assert r["content"] == "纯文本回复"
    assert "json" not in r


async def test_deepseek_api_error_returns_failure():
    svc = _make_service("deepseek")

    class _Boom:
        async def create(self, **kwargs):
            raise RuntimeError("network down")

    class _Chat:
        completions = _Boom()

    class _Client:
        chat = _Chat()

    svc._openai_client = _Client()
    r = await svc.think("sys", "user")
    assert r["success"] is False
    assert "network down" in r["error"]


# ===== Anthropic 调用（mock 客户端） =====

def _install_fake_anthropic(svc, text):
    class _Content:
        def __init__(self, t):
            self.text = t

    class _Usage:
        input_tokens = 5
        output_tokens = 7

    class _Resp:
        content = []
        usage = _Usage()

    class _Messages:
        async def create(self, **kwargs):
            r = _Resp()
            r.content = [_Content(text)]
            return r

    class _Client:
        messages = _Messages()

    svc._anthropic_client = _Client()


async def test_anthropic_success():
    svc = _make_service("anthropic")
    _install_fake_anthropic(svc, '{"thinking": "t", "output": {"ok": true}}')
    r = await svc.think("sys", "user", output_format="json")
    assert r["success"] is True
    assert r["json"]["output"]["ok"] is True
