"""统计接口测试：Dashboard 统计字段与用户隔离"""
import uuid


async def test_stats_fields_and_isolation(client, auth_headers):
    headers = auth_headers["headers"]
    # 初始 stats（新用户全 0，kb_routes 为知识库条数 > 0）
    s = (await client.get("/api/stats/", headers=headers)).json()
    assert s["kb_routes"] > 0          # 知识库路线数（151）
    assert s["user_routes"] == 0
    assert s["gear_items"] == 0
    assert s["trips"] == 0
    assert s["plans"] == 0
    assert s["recent_plans"] == []

    # 造数据：1 条规划 + 1 件装备
    await client.post("/api/plans/", headers=headers, json={"title": "统计测试方案"})
    await client.post("/api/equipment/init-defaults")
    cats = (await client.get("/api/equipment/categories")).json()
    await client.post("/api/equipment/items", headers=headers, json={
        "category_id": cats[0]["id"], "name": "统计测试装备", "brand": "", "model": "",
        "weight": 500, "quantity": 1, "description": "",
    })

    s2 = (await client.get("/api/stats/", headers=headers)).json()
    assert s2["plans"] == 1
    assert s2["gear_items"] == 1
    assert len(s2["recent_plans"]) == 1
    assert s2["recent_plans"][0]["title"] == "统计测试方案"
    assert s2["recent_plans"][0]["status"] in ("draft", "completed", "planning", "failed")


async def test_stats_user_isolation(client, auth_headers, second_user):
    headers = auth_headers["headers"]
    await client.post("/api/plans/", headers=headers, json={"title": "用户A的方案"})
    s_b = (await client.get("/api/stats/", headers=second_user["headers"])).json()
    assert s_b["plans"] == 0  # 看不到别人的方案
    assert s_b["recent_plans"] == []


async def test_stats_requires_auth(client):
    assert (await client.get("/api/stats/")).status_code == 401
