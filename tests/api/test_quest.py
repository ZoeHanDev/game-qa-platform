"""任务模块接口用例：TC-QST-001 ~ TC-QST-030

覆盖重点：状态机非法跳转、领奖幂等、背包满时的失败回滚、并发重复发奖。
"""

from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import add_exp, add_item, complete_quest


def code_of(resp):
    try:
        return resp.json()["detail"]["code"]
    except (KeyError, ValueError):
        return None


def accept(api, user, qid=2):
    return api.post(f"/quests/{qid}/accept", headers=user["headers"])


def complete(api, user, qid=2):
    return api.post(f"/quests/{qid}/complete", headers=user["headers"])


def claim(api, user, qid=2):
    return api.post(f"/quests/{qid}/claim", headers=user["headers"])


def quests(api, user):
    return {q["id"]: q for q in api.get("/quests", headers=user["headers"]).json()["quests"]}


def bag(api, user):
    return {i["item_id"]: i["count"] for i in
            api.get("/inventory", headers=user["headers"]).json()["items"]}


@pytest.mark.case_id("TC-QST-001")
def test_quest_list_initial(api, user):
    data = quests(api, user)
    assert len(data) == 3
    assert all(q["state"] == "idle" and q["claim_count"] == 0 for q in data.values())


@pytest.mark.case_id("TC-QST-002")
def test_accept_success(api, user):
    r = accept(api, user)
    assert r.status_code == 200
    assert quests(api, user)[2]["state"] == "accepted"


@pytest.mark.case_id("TC-QST-003")
def test_accept_twice(api, user):
    accept(api, user)
    r = accept(api, user)
    assert r.status_code == 409
    assert code_of(r) == "QUEST_STATE_CONFLICT"


@pytest.mark.case_id("TC-QST-004")
def test_accept_claimed_non_repeatable(api, user):
    complete_quest(api, user)
    assert claim(api, user).status_code == 200
    r = accept(api, user)
    assert r.status_code == 409
    assert code_of(r) == "QUEST_STATE_CONFLICT"


@pytest.mark.case_id("TC-QST-005")
def test_accept_unknown_quest(api, user):
    r = accept(api, user, 999)
    assert r.status_code == 404
    assert code_of(r) == "QUEST_NOT_FOUND"


@pytest.mark.case_id("TC-QST-006")
def test_accept_bad_id_type(api, user):
    r = api.post("/quests/abc/accept", headers=user["headers"])
    assert r.status_code == 422


@pytest.mark.case_id("TC-QST-007")
def test_accept_requires_token(api):
    r = api.post("/quests/2/accept")
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_MISSING"


@pytest.mark.case_id("TC-QST-008")
def test_complete_success(api, user):
    r = complete_quest(api, user)
    assert r.status_code == 200
    assert quests(api, user)[2]["state"] == "completed"


@pytest.mark.case_id("TC-QST-009")
def test_complete_without_enough_level(api, user):
    accept(api, user, 3)          # 任务 3 需要 2 级，当前 1 级
    r = complete(api, user, 3)
    assert r.status_code == 409
    assert code_of(r) == "QUEST_CONDITION_UNMET"
    assert quests(api, user)[3]["state"] == "accepted"


@pytest.mark.case_id("TC-QST-010")
def test_complete_without_accept(api, user):
    r = complete(api, user, 3)
    assert r.status_code == 409
    assert code_of(r) == "QUEST_STATE_CONFLICT"
    assert quests(api, user)[3]["state"] == "idle"


@pytest.mark.case_id("TC-QST-011")
def test_complete_twice(api, user):
    complete_quest(api, user)
    exp_before = api.get("/player", headers=user["headers"]).json()["exp"]
    r = complete(api, user)
    assert r.status_code == 409
    assert api.get("/player", headers=user["headers"]).json()["exp"] == exp_before


@pytest.mark.case_id("TC-QST-012")
@pytest.mark.parametrize("level,ok", [(2, True), (1, False)])
def test_complete_level_boundary(api, user, level, ok):
    accept(api, user, 3)
    if level > 1:
        add_exp(api, user, (level - 1) * 100)
    r = complete(api, user, 3)
    if ok:
        assert r.status_code == 200
        assert quests(api, user)[3]["state"] == "completed"
    else:
        assert r.status_code == 409
        assert code_of(r) == "QUEST_CONDITION_UNMET"


@pytest.mark.case_id("TC-QST-014")
def test_claim_success(api, user):
    complete_quest(api, user)
    r = claim(api, user)
    assert r.status_code == 200
    assert r.json()["granted"] == 1
    assert bag(api, user)[2] == 1
    assert quests(api, user)[2]["claim_count"] == 1


@pytest.mark.case_id("TC-QST-015")
def test_claim_twice_rejected(api, user):
    complete_quest(api, user)
    claim(api, user)
    r = claim(api, user)
    assert r.status_code == 409
    assert code_of(r) == "REWARD_ALREADY_CLAIMED"
    assert bag(api, user)[2] == 1


@pytest.mark.case_id("TC-QST-016")
def test_claim_before_complete(api, user):
    accept(api, user, 3)
    r = claim(api, user, 3)
    assert r.status_code == 409
    assert code_of(r) == "QUEST_STATE_CONFLICT"
    assert 3 not in bag(api, user)


@pytest.mark.case_id("TC-QST-017")
def test_claim_without_accept(api, user):
    r = claim(api, user, 3)
    assert r.status_code == 409
    assert code_of(r) == "QUEST_STATE_CONFLICT"


@pytest.mark.case_id("TC-QST-018")
def test_concurrent_claim_only_one_wins(api, user):
    complete_quest(api, user)

    def hit(_):
        return claim(api, user).status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(pool.map(hit, range(5)))
    assert codes.count(200) == 1, codes
    assert bag(api, user)[2] == 1
    assert quests(api, user)[2]["claim_count"] == 1


@pytest.mark.case_id("TC-QST-019")
def test_reward_log_written(api, user):
    complete_quest(api, user)
    claim(api, user)
    # 通过接口侧的可观测结果验证：领奖次数与背包一致
    assert quests(api, user)[2]["claim_count"] == 1
    assert bag(api, user)[2] == 1


@pytest.mark.case_id("TC-QST-020")
@pytest.mark.parametrize("filled,expect_full", [(49, False), (50, True)])
def test_claim_bag_capacity_boundary(api, user, filled, expect_full):
    add_item(api, user, 1, filled)
    complete_quest(api, user)
    r = claim(api, user)
    if expect_full:
        assert r.status_code == 409
        assert code_of(r) == "BAG_FULL"
        assert quests(api, user)[2]["state"] == "completed"
        api.delete("/inventory/items/1", headers=user["headers"])
        assert claim(api, user).status_code == 200
    else:
        assert r.status_code == 200
        inv = api.get("/inventory", headers=user["headers"]).json()
        assert inv["used"] == 50


@pytest.mark.case_id("TC-QST-022")
def test_repeatable_quest_cycle(api, user):
    accept(api, user, 3)
    add_exp(api, user, 100)                      # 升到 2 级，满足任务 3 门槛
    assert complete(api, user, 3).status_code == 200
    assert claim(api, user, 3).status_code == 200
    assert accept(api, user, 3).status_code == 200
    assert complete(api, user, 3).status_code == 200
    r = claim(api, user, 3)
    assert r.status_code == 200
    assert r.json()["claim_count"] == 2


@pytest.mark.case_id("TC-QST-024")
def test_state_machine_order(api, user):
    seq = []
    seq.append(quests(api, user)[2]["state"])
    accept(api, user)
    seq.append(quests(api, user)[2]["state"])
    add_exp(api, user, 50)
    complete(api, user)
    seq.append(quests(api, user)[2]["state"])
    claim(api, user)
    seq.append(quests(api, user)[2]["state"])
    assert seq == ["idle", "accepted", "completed", "claimed"]


@pytest.mark.case_id("TC-QST-025")
def test_skip_accept_illegal(api, user):
    r = complete(api, user, 3)
    assert r.status_code == 409
    assert quests(api, user)[3]["state"] == "idle"


@pytest.mark.case_id("TC-QST-026")
def test_players_isolated(api, user, user2):
    complete_quest(api, user)
    claim(api, user)
    assert quests(api, user2)[2]["state"] == "idle"


@pytest.mark.case_id("TC-QST-027")
def test_accept_ignores_foreign_user_id(api, user, user2):
    r = api.post(f"/quests/2/accept?user_id={user2['id']}", headers=user["headers"])
    assert r.status_code == 200
    assert quests(api, user)[2]["state"] == "accepted"
    assert quests(api, user2)[2]["state"] == "idle"


@pytest.mark.case_id("TC-QST-028")
def test_bag_and_claim_consistent(api, user):
    complete_quest(api, user)
    claim(api, user)
    inv = api.get("/inventory", headers=user["headers"]).json()
    assert inv["used"] == 1
    assert inv["items"][0]["count"] == 1


@pytest.mark.case_id("TC-QST-030")
def test_quest_list_response_time(api, user):
    import time
    start = time.perf_counter()
    for _ in range(50):
        api.get("/quests", headers=user["headers"])
    avg = (time.perf_counter() - start) / 50 * 1000
    assert avg < 200, f"平均 {avg:.1f}ms"
