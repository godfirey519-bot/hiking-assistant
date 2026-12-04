"""BaseAgent 基类测试：消息构建 / LLM 提示构建 / 降级逻辑 / 序列化"""
import pytest

from app.agents.base import BaseAgent, AgentResult


class _DummyAgent(BaseAgent):
    name = "Dummy"
    role = "planner"

    @property
    def system_prompt(self) -> str:
        return "你是测试 Agent"

    @property
    def output_schema_hint(self) -> str:
        return '{"result": "ok"}'

    async def _execute_with_tools(self, user_input, context=None):
        return {"done": True, "input": user_input}


def test_build_user_message_plain():
    agent = _DummyAgent()
    msg = agent.build_user_message("去徒步")
    assert "## 用户需求" in msg
    assert "去徒步" in msg
    assert "上下文信息" not in msg


def test_build_user_message_with_context_filters_non_serializable():
    agent = _DummyAgent()
    msg = agent.build_user_message("去徒步", {
        "route": {"name": "武功山"},
        "days": 2,
        "callback": lambda x: x,   # 不可序列化，应被过滤
        "obj": object(),
    })
    assert "上下文信息" in msg
    assert "武功山" in msg
    assert "callback" not in msg
    assert "obj" not in msg


def test_build_llm_system_prompt_includes_schema():
    agent = _DummyAgent()
    prompt = agent._build_llm_system_prompt()
    assert "你是测试 Agent" in prompt
    assert "输出格式要求" in prompt
    assert '"thinking"' in prompt
    assert "期望的 output 结构" in prompt
    assert '{"result": "ok"}' in prompt


def test_to_dict():
    agent = _DummyAgent()
    d = agent.to_dict()
    assert d["name"] == "Dummy"
    assert d["role"] == "planner"
    assert isinstance(d["tools"], list)


def test_default_fallback_methods():
    agent = _DummyAgent()
    assert "Dummy" in agent._generate_thinking("x")

    class _Bare(BaseAgent):
        @property
        def system_prompt(self):
            return "x"

    b = _Bare()
    assert b.name == "base"
    assert b.role == "planner"
    assert "base" in b._generate_thinking("x")


async def test_think_falls_back_when_llm_unavailable(monkeypatch):
    """LLM 不可用 → think() 走规则降级 _execute_with_tools"""
    class _FakeLLM:
        available = False

    import app.services.llm_service as llm_mod
    monkeypatch.setattr(llm_mod, "get_llm_service", lambda: _FakeLLM())

    agent = _DummyAgent()
    result = await agent.think("去徒步")
    assert isinstance(result, AgentResult)
    assert result.success is True
    assert result.output == {"done": True, "input": "去徒步"}


async def test_think_uses_llm_when_available(monkeypatch):
    """LLM 可用且返回合法 JSON → 使用 LLM 结果"""
    class _FakeLLM:
        available = True

        async def think(self, **kwargs):
            return {"success": True, "json": {"thinking": "思考中", "output": {"x": 1}}, "content": ""}

    import app.services.llm_service as llm_mod
    monkeypatch.setattr(llm_mod, "get_llm_service", lambda: _FakeLLM())

    agent = _DummyAgent()
    result = await agent.think("去徒步")
    assert result.success is True
    assert result.output == {"x": 1}
    assert result.thinking == "思考中"
