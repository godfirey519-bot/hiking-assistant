"""装备规划 Agent 规则引擎测试：必备/建议/季节/高海拔分支"""
from app.agents.equipment_planner import EquipmentPlannerAgent


async def test_planner_basic_route():
    agent = EquipmentPlannerAgent()
    out = await agent._execute_with_tools("周末去徒步两天", {
        "route_data": {"difficulty": "中等", "duration_days": 2, "max_elevation_m": 1500},
        "user_gear": [],
    })
    assert out["total_items"] > 0
    assert "睡眠系统" in out["equipment_by_category"]
    assert out["conditions"]["difficulty"] == "中等"
    assert out["conditions"]["is_high_altitude"] is False
    assert out["conditions"]["is_winter"] is False
    # 必备装备优先级
    items = out["equipment_by_category"]["睡眠系统"]
    assert all(i["priority"] == "必备" for i in items)


async def test_planner_hard_route_adds_suggested():
    agent = EquipmentPlannerAgent()
    out = await agent._execute_with_tools("挑战困难路线", {
        "route_data": {"difficulty": "困难", "duration_days": 4, "max_elevation_m": 2000},
    })
    # 困难路线应有"建议"级别装备
    priorities = {i["priority"] for cat in out["equipment_by_category"].values() for i in cat}
    assert "建议" in priorities
    assert out["suggested_count"] >= 1


async def test_planner_high_altitude_adds_gear():
    agent = EquipmentPlannerAgent()
    out = await agent._execute_with_tools("去高海拔徒步", {
        "route_data": {"difficulty": "中等", "duration_days": 3, "max_elevation_m": 4500},
    })
    assert out["conditions"]["is_high_altitude"] is True
    # 高海拔应追加羽绒服（服装-上衣 的 按季节.高海拔）
    all_names = [i["name"] for cat in out["equipment_by_category"].values() for i in cat]
    assert "羽绒服" in all_names


async def test_planner_winter_adds_gear():
    agent = EquipmentPlannerAgent()
    out = await agent._execute_with_tools("冬天雪地穿越", {
        "route_data": {"difficulty": "中等", "duration_days": 2, "max_elevation_m": 1000},
    })
    assert out["conditions"]["is_winter"] is True
    all_names = [i["name"] for cat in out["equipment_by_category"].values() for i in cat]
    assert "羽绒服" in all_names


def test_planner_thinking_mentions_conditions():
    agent = EquipmentPlannerAgent()
    thinking = agent._generate_thinking("两天徒步", {
        "route_data": {"difficulty": "困难", "duration_days": 2, "max_elevation_m": 3200},
    })
    assert "EquipmentPlanner" in thinking
    assert "困难" in thinking
    assert "高难度路线额外提醒" in thinking  # 困难路线提示


def test_planner_build_user_message_includes_kb():
    agent = EquipmentPlannerAgent()
    msg = agent.build_user_message("徒步", {"route_data": {"difficulty": "中等"}})
    assert "参考知识库" in msg
    assert "睡眠系统" in msg
