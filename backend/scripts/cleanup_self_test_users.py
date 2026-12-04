"""清理自测产生的一次性账号（uitest_*/dbg_*）及其全部关联数据。

保留：demo（演示账号）、e2e_*、test_pwreset、gear_verify 等脚本依赖账号。
用法: python scripts/cleanup_self_test_users.py
"""
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8")
DB = r"D:\徒步助手\data\hiking.db"

conn = sqlite3.connect(DB)
cur = conn.cursor()

cur.execute("SELECT id, username FROM users WHERE username LIKE 'uitest_%' OR username LIKE 'dbg_%'")
targets = cur.fetchall()
print(f"待清理账号: {[(i, u) for i, u in targets]}")

for uid, uname in targets:
    # 关联数据按依赖顺序删除
    cur.execute("SELECT id FROM plans WHERE user_id=?", (uid,))
    plan_ids = [r[0] for r in cur.fetchall()]
    for pid in plan_ids:
        cur.execute("DELETE FROM plan_agent_logs WHERE plan_id=?", (pid,))
        cur.execute("DELETE FROM plan_sections WHERE plan_id=?", (pid,))
        cur.execute("DELETE FROM plan_shares WHERE plan_id=?", (pid,))
    cur.execute("DELETE FROM plans WHERE user_id=?", (uid,))

    cur.execute("SELECT id FROM trip_records WHERE user_id=?", (uid,))
    trip_ids = [r[0] for r in cur.fetchall()]
    for tid in trip_ids:
        cur.execute("DELETE FROM trip_media WHERE trip_id=?", (tid,))
        cur.execute("DELETE FROM trip_gear WHERE trip_id=?", (tid,))
    cur.execute("DELETE FROM trip_records WHERE user_id=?", (uid,))

    cur.execute("SELECT id FROM routes WHERE user_id=?", (uid,))
    route_ids = [r[0] for r in cur.fetchall()]
    for rid in route_ids:
        cur.execute("DELETE FROM route_waypoints WHERE route_id=?", (rid,))
    cur.execute("DELETE FROM routes WHERE user_id=?", (uid,))

    cur.execute("DELETE FROM gear_items WHERE user_id=?", (uid,))
    cur.execute("DELETE FROM backpacks WHERE user_id=?", (uid,))
    cur.execute("DELETE FROM users WHERE id=?", (uid,))
    print(f"  ✅ 已删除 {uname} (id={uid})：方案{len(plan_ids)} 记录{len(trip_ids)} 路线{len(route_ids)}")

conn.commit()
cur.execute("SELECT COUNT(*) FROM users")
print(f"\n剩余用户数: {cur.fetchone()[0]}")
conn.close()
