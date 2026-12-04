"""Orchestrator Agent 测试：任务分解 + thinking 关键信息识别"""
from app.agents.orchestrator import OrchestratorAgent


async def test_orchestrator_task_decomposition():
    agent = OrchestratorAgent()
    out = await agent._execute_with_tools("国庆去武功山徒步两天，新手，需要装备推荐")
    assert out["user_intent"].startswith("国庆去武功山")
    agents = [t["agent"] for t in out["tasks"]]
    assert agents == ["RouteAnalyst", "EquipmentPlanner", "EquipmentReviewer", "SafetyAssessor", "Synthesizer"]
    # 依赖关系正确
    synth = next(t for t in out["tasks"] if t["agent"] == "Synthesizer")
    assert "EquipmentReviewer" in synth["depends_on"]
    assert "SafetyAssessor" in synth["depends_on"]
    assert "execution_plan" in out


def test_orchestrator_thinking_detects_destination():
    agent = OrchestratorAgent()
    t = agent._generate_thinking("国庆去武功山徒步")
    assert "检测到具体目的地提及" in t
    assert "RouteAnalyst" in t


def test_orchestrator_thinking_detects_equipment_and_duration():
    agent = OrchestratorAgent()
    t = agent._generate_thinking("准备下周末去徒步两天，需要带什么装备")
    assert "检测到装备相关需求" in t
    assert "检测到时间/日期信息" in t


def test_orchestrator_thinking_detects_newbie():
    agent = OrchestratorAgent()
    t = agent._generate_thinking("第一次徒步，新手请教")
    assert "新手" in t
    assert "装备和安全建议需要更加保守" in t


def test_orchestrator_thinking_minimal_input():
    agent = OrchestratorAgent()
    t = agent._generate_thinking("随便问问")
    # 即使没有关键信息，也应输出完整任务分解
    assert "任务分解" in t
    assert "Synthesizer" in t
