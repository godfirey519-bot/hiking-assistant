"""路线 API 测试：CRUD + GPX 上传解析 + 权限隔离 + 错误处理"""
import io
import uuid

SAMPLE_GPX = """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">
  <trk><name>测试轨迹</name><trkseg>
    <trkpt lat="30.10" lon="114.10"><ele>50</ele></trkpt>
    <trkpt lat="30.11" lon="114.11"><ele>120</ele></trkpt>
    <trkpt lat="30.12" lon="114.12"><ele>260</ele></trkpt>
    <trkpt lat="30.13" lon="114.13"><ele>200</ele></trkpt>
    <trkpt lat="30.10" lon="114.10"><ele>50</ele></trkpt>
  </trkseg></trk>
</gpx>"""


def _gpx_file(name="test.gpx"):
    return {"file": (name, io.BytesIO(SAMPLE_GPX.encode("utf-8")), "application/gpx+xml")}


async def test_create_list_get_route(client, auth_headers):
    headers = auth_headers["headers"]
    # 手动创建路线
    r = await client.post("/api/routes/", headers=headers, json={
        "name": "测试路线A", "description": "手动创建",
        "distance": 12000, "elevation_gain": 800, "elevation_loss": 780,
        "max_elevation": 1500, "min_elevation": 700,
        "difficulty": "moderate", "duration_days": 1,
        "start_point": "30.1,114.1", "end_point": "30.2,114.2",
    })
    assert r.status_code == 200
    route = r.json()
    assert route["name"] == "测试路线A"

    # 列表
    routes = (await client.get("/api/routes/", headers=headers)).json()
    assert any(x["id"] == route["id"] for x in routes)

    # 详情（无 waypoints）
    got = await client.get(f"/api/routes/{route['id']}", headers=headers)
    assert got.status_code == 200
    assert got.json()["waypoints"] == []

    # 删除
    d = await client.delete(f"/api/routes/{route['id']}", headers=headers)
    assert d.status_code == 200
    assert (await client.get(f"/api/routes/{route['id']}", headers=headers)).status_code == 404


async def test_gpx_upload_parses(client, auth_headers):
    headers = auth_headers["headers"]
    r = await client.post("/api/routes/upload-gpx", headers=headers, files=_gpx_file())
    assert r.status_code == 200
    data = r.json()
    assert data["success"] is True
    assert data["waypoint_count"] >= 3
    route = data["route"]
    assert route["distance"] > 0
    assert route["elevation_gain"] > 0
    assert len(route["waypoints"]) >= 3
    # 轨迹点结构
    wp = route["waypoints"][0]
    assert "lat" in wp and "lng" in wp

    # 上传后详情接口也能取到 waypoints
    detail = (await client.get(f"/api/routes/{route['id']}", headers=headers)).json()
    assert len(detail["waypoints"]) == len(route["waypoints"])


async def test_gpx_upload_rejects_non_gpx(client, auth_headers):
    r = await client.post(
        "/api/routes/upload-gpx", headers=auth_headers["headers"],
        files={"file": ("bad.txt", io.BytesIO(b"not a gpx"), "text/plain")},
    )
    assert r.status_code == 400


async def test_gpx_upload_rejects_invalid_content(client, auth_headers):
    r = await client.post(
        "/api/routes/upload-gpx", headers=auth_headers["headers"],
        files={"file": ("broken.gpx", io.BytesIO(b"<gpx>invalid"), "application/gpx+xml")},
    )
    assert r.status_code == 400


async def test_routes_permission_isolation(client, auth_headers, second_user):
    r = await client.post("/api/routes/upload-gpx", headers=auth_headers["headers"], files=_gpx_file("iso.gpx"))
    rid = r.json()["route"]["id"]

    # 他人不可见/不可删
    others = (await client.get("/api/routes/", headers=second_user["headers"])).json()
    assert not any(x["id"] == rid for x in others)
    assert (await client.get(f"/api/routes/{rid}", headers=second_user["headers"])).status_code == 404
    assert (await client.delete(f"/api/routes/{rid}", headers=second_user["headers"])).status_code == 404


async def test_routes_require_auth(client):
    assert (await client.get("/api/routes/")).status_code == 401
    assert (await client.post("/api/routes/", json={"name": "x", "distance": 0})).status_code == 401
