"""冒烟脚本：确认服务能起、核心链路能走通、故障开关能生效。

这不是最终自动化用例集（那在 tests/api/ 下用 pytest 写），
只用于搭建阶段确认服务可用。
"""

import requests

BASE = "http://127.0.0.1:8010/api/v1"


def call(method, path, token=None, **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = requests.request(method, BASE + path, headers=headers, timeout=5, **kw)
    return r.status_code, r.json()


print("reset", call("POST", "/_reset"))
print("health", requests.get("http://127.0.0.1:8010/health", timeout=5).json())

code, body = call("POST", "/auth/login", json={"username": "tester", "password": "Passw0rd1"})
print("login", code, body.get("username"))
tok = body["token"]

print("player", call("GET", "/player", tok))
print("add exp 60", call("POST", "/player/exp", tok, json={"amount": 60}))

print("quests", [q["state"] for q in call("GET", "/quests", tok)[1]["quests"]])
print("accept q2", call("POST", "/quests/2/accept", tok))
print("complete q2", call("POST", "/quests/2/complete", tok))
print("claim q2", call("POST", "/quests/2/claim", tok))
print("claim q2 again (应 409)", call("POST", "/quests/2/claim", tok))

print("fault on", call("POST", "/_faults/duplicate_claim", json={"enabled": True}))
print("claim q2 under fault (应成功=缺陷)", call("POST", "/quests/2/claim", tok))
print("fault off", call("POST", "/_faults/duplicate_claim", json={"enabled": False}))

print("bag", call("GET", "/inventory", tok))
print("bad count", call("POST", "/inventory/items", tok, json={"item_id": 1, "count": -1}))
print("overflow 60", call("POST", "/inventory/items", tok, json={"item_id": 1, "count": 60}))
print("weak pwd", call("POST", "/auth/register", json={"username": "u_weak", "password": "123"}))
print("dup user", call("POST", "/auth/register", json={"username": "tester", "password": "Passw0rd1"}))
