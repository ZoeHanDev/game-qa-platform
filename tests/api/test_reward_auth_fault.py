"""奖励、鉴权与故障注入用例：TC-RWD / TC-AUT / TC-FLT"""

from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import add_exp, add_item, complete_quest


def code_of(resp):
    try:
        return resp.json()["detail"]["code"]
    except (KeyError, ValueError):
        return None


def gold(api, user):
    return api.get("/player", headers=user["headers"]).json()["gold"]


# ---------------- 每日奖励 ----------------

@pytest.mark.case_id("TC-RWD-001")
def test_daily_reward_first_claim(api, user):
    r = api.post("/rewards/daily", headers=user["headers"])
    assert r.status_code == 200
    assert r.json()["gold"] == 100
    assert gold(api, user) == 100


@pytest.mark.case_id("TC-RWD-002")
def test_daily_reward_twice(api, user):
    api.post("/rewards/daily", headers=user["headers"])
    r = api.post("/rewards/daily", headers=user["headers"])
    assert r.status_code == 409
    assert code_of(r) == "REWARD_ALREADY_CLAIMED"
    assert gold(api, user) == 100


@pytest.mark.case_id("TC-RWD-003")
def test_daily_reward_concurrent(api, user):
    def hit(_):
        return api.post("/rewards/daily", headers=user["headers"]).status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(pool.map(hit, range(5)))
    assert codes.count(200) == 1, codes
    assert gold(api, user) == 100


@pytest.mark.case_id("TC-RWD-004")
def test_daily_reward_bag_full(api, user):
    add_item(api, user, 1, 50)
    r = api.post("/rewards/daily", headers=user["headers"])
    assert r.status_code == 409
    assert code_of(r) == "BAG_FULL"
    assert gold(api, user) == 0


@pytest.mark.case_id("TC-RWD-005")
def test_daily_reward_requires_token(api):
    r = api.post("/rewards/daily")
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_MISSING"


@pytest.mark.case_id("TC-RWD-006")
def test_daily_reward_per_user(api, user, user2):
    assert api.post("/rewards/daily", headers=user["headers"]).status_code == 200
    assert api.post("/rewards/daily", headers=user2["headers"]).status_code == 200
    assert gold(api, user2) == 100


# ---------------- 鉴权 ----------------

@pytest.mark.case_id("TC-AUT-001")
def test_logout_blocks_all_protected(api, login):
    api.post("/auth/logout", headers=login["headers"])
    for path in ("/auth/profile", "/player", "/quests", "/inventory"):
        r = api.get(path, headers=login["headers"])
        assert r.status_code == 401, path
        assert code_of(r) == "TOKEN_INVALID", path


@pytest.mark.case_id("TC-AUT-002")
def test_token_expired_fault(api, login, fault):
    fault.on("token_expired")
    r = api.get("/auth/profile", headers=login["headers"])
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_EXPIRED"
    fault.off("token_expired")
    assert api.get("/auth/profile", headers=login["headers"]).status_code == 200


@pytest.mark.case_id("TC-AUT-003")
def test_no_auth_fault_lets_anonymous_in(api, fault):
    """缺陷版本：开启 no_auth 后无 Token 也能拿到数据，用例应抓到这次失败。"""
    assert api.get("/auth/profile").status_code == 401
    fault.on("no_auth")
    r = api.get("/auth/profile")
    assert r.status_code == 200, "开关生效时应复现越权缺陷"
    fault.off("no_auth")
    assert api.get("/auth/profile").status_code == 401


@pytest.mark.case_id("TC-AUT-004")
def test_error_body_contract(api, user):
    cases = [
        api.post("/player/exp", json={"amount": 0}, headers=user["headers"]),  # 400
        api.get("/auth/profile"),                                               # 401
        api.get("/inventory?user_id=99", headers=user["headers"]),              # 403
        api.post("/quests/999/accept", headers=user["headers"]),                # 404
        api.post("/quests/2/claim", headers=user["headers"]),                   # 409
    ]
    for r in cases:
        detail = r.json()["detail"]
        assert set(detail) == {"code", "message"}, r.text
        assert detail["code"] == detail["code"].upper()
        assert "_" in detail["code"] or detail["code"].isalpha()


@pytest.mark.case_id("TC-AUT-005")
def test_no_stacktrace_leak(api, user):
    r = api.post("/player/exp", json={"amount": 0}, headers=user["headers"])
    body = r.text
    for token in ("Traceback", "sqlite3", ".py\", line", "C:\\"):
        assert token not in body


@pytest.mark.case_id("TC-AUT-006")
def test_sql_injection_username(api):
    r = api.post("/auth/register",
                 json={"username": '"; DROP TABLE users;--', "password": "Passw0rd1"})
    assert r.status_code == 400
    assert code_of(r) == "USERNAME_INVALID"
    assert api.post("/auth/login", json={"username": "tester", "password": "Passw0rd1"}).status_code == 200


# ---------------- 故障注入：证明用例能抓到缺陷 ----------------

@pytest.mark.case_id("TC-FLT-001")
def test_fault_duplicate_claim(api, user):
    complete_quest(api, user)
    assert api.post("/quests/2/claim", headers=user["headers"]).status_code == 200
    assert api.post("/quests/2/claim", headers=user["headers"]).status_code == 409

    api.post("/_faults/duplicate_claim", json={"enabled": True})
    r = api.post("/quests/2/claim", headers=user["headers"])
    assert r.status_code == 200, "开关打开时应复现重复领奖"
    assert r.json()["claim_count"] == 2

    api.post("/_faults/duplicate_claim", json={"enabled": False})
    assert api.post("/quests/2/claim", headers=user["headers"]).status_code == 409


@pytest.mark.case_id("TC-FLT-002")
def test_fault_race_claim(api, user):
    complete_quest(api, user)
    api.post("/_faults/race_claim", json={"enabled": True})

    def hit(_):
        return api.post("/quests/2/claim", headers=user["headers"]).status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(pool.map(hit, range(5)))
    assert codes.count(200) >= 2, codes


@pytest.mark.case_id("TC-FLT-003")
def test_fault_negative_reward(api, user):
    add_item(api, user, 2, 5)
    complete_quest(api, user)
    api.post("/_faults/negative_reward", json={"enabled": True})
    r = api.post("/quests/2/claim", headers=user["headers"])
    assert r.status_code == 200
    assert r.json()["granted"] == -1
    inv = api.get("/inventory", headers=user["headers"]).json()
    assert inv["items"][0]["count"] == 4


@pytest.mark.case_id("TC-FLT-004")
def test_fault_overflow(api, user):
    add_item(api, user, 1, 50)
    api.post("/_faults/overflow", json={"enabled": True})
    assert api.post("/inventory/items", json={"item_id": 2, "count": 5},
                    headers=user["headers"]).status_code == 200
    assert api.get("/inventory", headers=user["headers"]).json()["used"] == 55


@pytest.mark.case_id("TC-FLT-005")
def test_fault_weak_password(api):
    api.post("/_faults/weak_password", json={"enabled": True})
    assert api.post("/auth/register",
                    json={"username": "qa_weak", "password": "123456"}).status_code == 201
    api.post("/_faults/weak_password", json={"enabled": False})
    assert api.post("/auth/register",
                    json={"username": "qa_weak2", "password": "123456"}).status_code == 400


@pytest.mark.case_id("TC-FLT-006")
def test_fault_unbounded_exp(api, user):
    for _ in range(6):
        add_exp(api, user, 1000)
    assert api.get("/player", headers=user["headers"]).json()["level"] == 60
    api.post("/_faults/unbounded_exp", json={"enabled": True})
    body = api.post("/player/exp", json={"amount": 1000}, headers=user["headers"]).json()
    assert body["level"] > 60


@pytest.mark.case_id("TC-FLT-007")
def test_fault_unknown_name(api):
    r = api.post("/_faults/not_exist", json={"enabled": True})
    assert r.status_code == 404
    assert code_of(r) == "FAULT_NOT_FOUND"


@pytest.mark.case_id("TC-FLT-008")
def test_reset_clears_faults_and_data(api, user, fault):
    fault.on("overflow")
    add_item(api, user, 1, 60)
    api.post("/_reset")
    state = api.get("/_faults").json()["faults"]
    assert all(v is False for v in state.values())
    assert api.post("/auth/login",
                    json={"username": "tester", "password": "Passw0rd1"}).status_code == 200
