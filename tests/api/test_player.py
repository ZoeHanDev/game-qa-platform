"""角色模块接口用例：TC-PLY-001 ~ TC-PLY-015"""

import pytest
from concurrent.futures import ThreadPoolExecutor


def code_of(resp):
    try:
        return resp.json()["detail"]["code"]
    except (KeyError, ValueError):
        return None


@pytest.mark.case_id("TC-PLY-001")
def test_player_initial(api, user):
    body = api.get("/player", headers=user["headers"]).json()
    assert (body["level"], body["exp"], body["gold"]) == (1, 0, 0)


@pytest.mark.case_id("TC-PLY-002")
@pytest.mark.parametrize("amount,level,exp", [
    (1, 1, 1), (99, 1, 99), (100, 2, 0), (101, 2, 1), (1000, 11, 0),
])
def test_exp_boundaries(api, user, amount, level, exp):
    body = api.post("/player/exp", json={"amount": amount}, headers=user["headers"]).json()
    assert (body["level"], body["exp"]) == (level, exp)


@pytest.mark.case_id("TC-PLY-003")
@pytest.mark.parametrize("amount", [0, -50])
def test_exp_non_positive_rejected(api, user, amount):
    r = api.post("/player/exp", json={"amount": amount}, headers=user["headers"])
    assert r.status_code == 400
    assert code_of(r) == "EXP_AMOUNT_INVALID"
    assert api.get("/player", headers=user["headers"]).json()["exp"] == 0


@pytest.mark.case_id("TC-PLY-004")
def test_exp_over_single_limit(api, user):
    r = api.post("/player/exp", json={"amount": 1001}, headers=user["headers"])
    assert r.status_code == 400
    assert code_of(r) == "EXP_AMOUNT_TOO_LARGE"


@pytest.mark.case_id("TC-PLY-005")
def test_exp_type_invalid(api, user):
    r = api.post("/player/exp", json={"amount": "abc"}, headers=user["headers"])
    assert r.status_code == 422


@pytest.mark.case_id("TC-PLY-006")
def test_level_cap_at_60(api, user):
    for _ in range(5):
        api.post("/player/exp", json={"amount": 1000}, headers=user["headers"])
    api.post("/player/exp", json={"amount": 890}, headers=user["headers"])
    body = api.get("/player", headers=user["headers"]).json()
    assert (body["level"], body["exp"]) == (59, 90)
    body = api.post("/player/exp", json={"amount": 100}, headers=user["headers"]).json()
    assert body["level"] == 60
    assert body["exp"] == 0


@pytest.mark.case_id("TC-PLY-007")
def test_no_overflow_at_max_level(api, user):
    for _ in range(6):
        api.post("/player/exp", json={"amount": 1000}, headers=user["headers"])
    for _ in range(3):
        body = api.post("/player/exp", json={"amount": 1000}, headers=user["headers"]).json()
        assert body["level"] == 60
        assert body["exp"] >= 0


@pytest.mark.case_id("TC-PLY-008")
def test_concurrent_exp_no_lost_update(api, user):
    def hit(_):
        return api.post("/player/exp", json={"amount": 10}, headers=user["headers"]).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(hit, range(10)))
    assert codes.count(200) == 10
    body = api.get("/player", headers=user["headers"]).json()
    assert (body["level"], body["exp"]) in [(2, 0), (1, 100)]


@pytest.mark.case_id("TC-PLY-009")
def test_player_requires_token(api):
    r = api.get("/player")
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_MISSING"


@pytest.mark.case_id("TC-PLY-010")
def test_player_returns_own_data_only(api, user, user2):
    body = api.get("/player", headers=user2["headers"]).json()
    assert body["user_id"] == user2["id"]
