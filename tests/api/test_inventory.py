"""背包模块接口用例：TC-INV-001 ~ TC-INV-024"""

from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import add_item


def code_of(resp):
    try:
        return resp.json()["detail"]["code"]
    except (KeyError, ValueError):
        return None


def bag(api, user):
    return api.get("/inventory", headers=user["headers"]).json()


def count_of(api, user, item_id):
    for i in bag(api, user)["items"]:
        if i["item_id"] == item_id:
            return i["count"]
    return 0


@pytest.mark.case_id("TC-INV-001")
def test_empty_bag(api, user):
    body = bag(api, user)
    assert (body["used"], body["capacity"], body["items"]) == (0, 50, [])


@pytest.mark.case_id("TC-INV-002")
def test_add_item(api, user):
    r = add_item(api, user, 1, 1)
    assert r.status_code == 200
    assert r.json()["count"] == 1
    assert bag(api, user)["used"] == 1


@pytest.mark.case_id("TC-INV-003")
def test_add_same_item_stacks(api, user):
    add_item(api, user, 1, 1)
    add_item(api, user, 1, 2)
    assert count_of(api, user, 1) == 3
    # 容量口径按“道具总数量”计算，同类道具叠加后占用变为 3
    assert bag(api, user)["used"] == 3


@pytest.mark.case_id("TC-INV-004")
@pytest.mark.parametrize("count", [0, -2])
def test_add_invalid_count(api, user, count):
    r = add_item(api, user, 1, count)
    assert r.status_code == 400
    assert code_of(r) == "COUNT_INVALID"


@pytest.mark.case_id("TC-INV-005")
def test_add_unknown_item(api, user):
    r = add_item(api, user, 999, 1)
    assert r.status_code == 404
    assert code_of(r) == "ITEM_NOT_FOUND"


@pytest.mark.case_id("TC-INV-006")
@pytest.mark.parametrize("filled,ok", [(49, True), (50, False)])
def test_capacity_boundary(api, user, filled, ok):
    add_item(api, user, 1, filled)
    r = add_item(api, user, 2, 1)
    if ok:
        assert r.status_code == 200
        assert bag(api, user)["used"] == 50
    else:
        assert r.status_code == 409
        assert code_of(r) == "BAG_FULL"
        assert bag(api, user)["used"] == 50


@pytest.mark.case_id("TC-INV-008")
def test_add_batch_over_capacity(api, user):
    r = add_item(api, user, 1, 51)
    assert r.status_code == 409
    assert code_of(r) == "BAG_FULL"
    assert bag(api, user)["used"] == 0


@pytest.mark.case_id("TC-INV-009")
def test_capacity_counts_total_not_slots(api, user):
    add_item(api, user, 1, 30)
    r = add_item(api, user, 2, 21)
    assert r.status_code == 409
    assert code_of(r) == "BAG_FULL"


@pytest.mark.case_id("TC-INV-010")
def test_use_item(api, user):
    add_item(api, user, 1, 5)
    r = api.post("/inventory/use", json={"item_id": 1, "count": 2}, headers=user["headers"])
    assert r.status_code == 200
    assert r.json()["count"] == 3


@pytest.mark.case_id("TC-INV-011")
def test_use_all_removes_item(api, user):
    add_item(api, user, 1, 3)
    r = api.post("/inventory/use", json={"item_id": 1, "count": 3}, headers=user["headers"])
    assert r.status_code == 200
    assert r.json()["count"] == 0
    assert bag(api, user)["used"] == 0


@pytest.mark.case_id("TC-INV-012")
def test_use_more_than_owned(api, user):
    add_item(api, user, 1, 2)
    r = api.post("/inventory/use", json={"item_id": 1, "count": 3}, headers=user["headers"])
    assert r.status_code == 409
    assert code_of(r) == "ITEM_NOT_ENOUGH"
    assert count_of(api, user, 1) == 2


@pytest.mark.case_id("TC-INV-013")
def test_use_missing_item(api, user):
    r = api.post("/inventory/use", json={"item_id": 3, "count": 1}, headers=user["headers"])
    assert r.status_code == 409
    assert code_of(r) == "ITEM_NOT_ENOUGH"


@pytest.mark.case_id("TC-INV-014")
@pytest.mark.parametrize("count", [0, -1])
def test_use_invalid_count(api, user, count):
    add_item(api, user, 1, 5)
    r = api.post("/inventory/use", json={"item_id": 1, "count": count},
                 headers=user["headers"])
    assert r.status_code == 400
    assert code_of(r) == "COUNT_INVALID"
    assert count_of(api, user, 1) == 5


@pytest.mark.case_id("TC-INV-015")
def test_discard_item(api, user):
    add_item(api, user, 1, 2)
    r = api.delete("/inventory/items/1", headers=user["headers"])
    assert r.status_code == 200
    assert count_of(api, user, 1) == 0


@pytest.mark.case_id("TC-INV-016")
def test_discard_missing_item(api, user):
    r = api.delete("/inventory/items/3", headers=user["headers"])
    assert r.status_code == 404
    assert code_of(r) == "ITEM_NOT_FOUND"


@pytest.mark.case_id("TC-INV-017")
def test_forbidden_cross_user_query(api, user, user2):
    r = api.get(f"/inventory?user_id={user2['id']}", headers=user["headers"])
    assert r.status_code == 403
    assert code_of(r) == "FORBIDDEN"


@pytest.mark.case_id("TC-INV-018")
def test_inventory_requires_token(api):
    r = api.get("/inventory")
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_MISSING"


@pytest.mark.case_id("TC-INV-019")
def test_concurrent_add_never_exceeds_capacity(api, user):
    add_item(api, user, 1, 45)

    def hit(_):
        return add_item(api, user, 2, 2).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(hit, range(10)))
    used = bag(api, user)["used"]
    assert used <= 50
    assert 500 not in codes
    assert codes.count(200) == 2, codes


@pytest.mark.case_id("TC-INV-020")
def test_concurrent_use_no_negative_stock(api, user):
    add_item(api, user, 1, 3)

    def hit(_):
        return api.post("/inventory/use", json={"item_id": 1, "count": 1},
                        headers=user["headers"]).status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(pool.map(hit, range(5)))
    assert codes.count(200) == 3, codes
    assert count_of(api, user, 1) in (0,)


@pytest.mark.case_id("TC-INV-021")
def test_add_then_query_consistent(api, user):
    add_item(api, user, 1, 7)
    assert count_of(api, user, 1) == 7


@pytest.mark.case_id("TC-INV-022")
def test_item_id_type_error(api, user):
    r = api.post("/inventory/items", json={"item_id": "abc", "count": 1},
                 headers=user["headers"])
    assert r.status_code == 422


@pytest.mark.case_id("TC-INV-023")
def test_float_count_rejected(api, user):
    r = api.post("/inventory/items", json={"item_id": 1, "count": 1.5},
                 headers=user["headers"])
    assert r.status_code == 422
    assert bag(api, user)["used"] == 0
