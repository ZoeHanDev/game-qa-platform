"""账号模块接口用例：TC-AUTH-001 ~ TC-AUTH-028"""

import time

import pytest


def register(api, username, password):
    return api.post("/auth/register", json={"username": username, "password": password})


def login(api, username, password):
    return api.post("/auth/login", json={"username": username, "password": password})


def code_of(resp):
    try:
        return resp.json()["detail"]["code"]
    except (KeyError, ValueError):
        return None


@pytest.mark.case_id("TC-AUTH-001")
def test_register_success(api):
    r = register(api, "qa_auto01", "Passw0rd1")
    assert r.status_code == 201
    assert r.json()["username"] == "qa_auto01"
    assert isinstance(r.json()["user_id"], int)


@pytest.mark.case_id("TC-AUTH-002")
def test_register_duplicate(api):
    register(api, "qa_dup", "Passw0rd1")
    r = register(api, "qa_dup", "Passw0rd1")
    assert r.status_code == 409
    assert code_of(r) == "USER_EXISTS"


@pytest.mark.case_id("TC-AUTH-003")
@pytest.mark.parametrize("name,ok", [("abc", True), ("a" * 20, True),
                                     ("ab", False), ("a" * 21, False)])
def test_username_length_boundary(api, name, ok):
    r = register(api, name, "Passw0rd1")
    if ok:
        assert r.status_code == 201
    else:
        assert r.status_code == 400
        assert code_of(r) == "USERNAME_INVALID"


@pytest.mark.case_id("TC-AUTH-007")
def test_username_invalid_chars(api):
    for name in ("马子涵", "qa test", "qa@test", "qa-test"):
        r = register(api, name, "Passw0rd1")
        assert r.status_code == 400, name
        assert code_of(r) == "USERNAME_INVALID"


@pytest.mark.case_id("TC-AUTH-009")
@pytest.mark.parametrize("pwd,ok", [("Passw0rd", True), ("Pass012", False),
                                    ("12345678", False), ("abcdefgh", False)])
def test_password_strength(api, pwd, ok):
    r = register(api, "qa_pwd_" + pwd[:4], pwd)
    if ok:
        assert r.status_code == 201
    else:
        assert r.status_code == 400
        assert code_of(r) == "PASSWORD_WEAK"


@pytest.mark.case_id("TC-AUTH-013")
def test_password_too_long(api):
    r = register(api, "qa_longpwd", "Passw0rd" + "a1" * 13)
    assert r.status_code == 400
    assert code_of(r) == "PASSWORD_WEAK"


@pytest.mark.case_id("TC-AUTH-014")
def test_register_missing_field(api):
    r = api.post("/auth/register", json={"username": "qa_field"})
    assert r.status_code == 422


@pytest.mark.case_id("TC-AUTH-015")
def test_register_creates_player(api, user):
    r = api.get("/player", headers=user["headers"])
    assert r.status_code == 200
    body = r.json()
    assert (body["level"], body["exp"], body["gold"]) == (1, 0, 0)


@pytest.mark.case_id("TC-AUTH-016")
def test_login_success(api, login):
    assert login["token"]
    assert api.get("/auth/profile", headers=login["headers"]).status_code == 200


@pytest.mark.case_id("TC-AUTH-017")
def test_login_uniform_error(api, login):
    wrong = login_(api, "tester", "WrongPass1")
    missing = login_(api, "nobody_here", "WrongPass1")
    assert wrong.status_code == missing.status_code == 401
    assert code_of(wrong) == code_of(missing) == "BAD_CREDENTIALS"
    assert wrong.json()["detail"]["message"] == missing.json()["detail"]["message"]


def login_(api, u, p):
    return api.post("/auth/login", json={"username": u, "password": p})


@pytest.mark.case_id("TC-AUTH-018")
def test_four_failures_then_success(api, login):
    for _ in range(4):
        login_(api, "tester", "WrongPass1")
    r = login_(api, "tester", "Passw0rd1")
    assert r.status_code == 200


@pytest.mark.case_id("TC-AUTH-019")
def test_account_locked_after_five_failures(api, login):
    for _ in range(5):
        login_(api, "tester", "WrongPass1")
    r = login_(api, "tester", "Passw0rd1")
    assert r.status_code == 423
    assert code_of(r) == "ACCOUNT_LOCKED"


@pytest.mark.case_id("TC-AUTH-020")
def test_locked_account_recovers_after_reset(api, login):
    for _ in range(5):
        login_(api, "tester", "WrongPass1")
    assert login_(api, "tester", "Passw0rd1").status_code == 423
    api.post("/_reset")
    assert login_(api, "tester", "Passw0rd1").status_code == 200


@pytest.mark.case_id("TC-AUTH-021")
def test_token_grants_access(api, login):
    r = api.get("/auth/profile", headers=login["headers"])
    assert r.status_code == 200
    assert r.json()["username"] == "tester"


@pytest.mark.case_id("TC-AUTH-022")
def test_multi_login_tokens_both_valid(api, login):
    r = login_(api, "tester", "Passw0rd1")
    token2 = r.json()["token"]
    assert token2 != login["token"]
    for t in (login["token"], token2):
        assert api.get("/auth/profile", headers={"Authorization": f"Bearer {t}"}).status_code == 200


@pytest.mark.case_id("TC-AUTH-023")
def test_token_ttl_is_120_minutes(api, login):
    body = login_(api, "tester", "Passw0rd1").json()
    from datetime import datetime, timezone
    exp = datetime.fromisoformat(body["expires_at"])
    delta = (exp - datetime.now(timezone.utc)).total_seconds()
    assert 119 * 60 <= delta <= 120 * 60


@pytest.mark.case_id("TC-AUTH-024")
def test_logout_invalidates_token(api, login):
    assert api.post("/auth/logout", headers=login["headers"]).status_code == 200
    r = api.get("/auth/profile", headers=login["headers"])
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_INVALID"


@pytest.mark.case_id("TC-AUTH-025")
def test_logout_twice(api, login):
    api.post("/auth/logout", headers=login["headers"])
    r = api.post("/auth/logout", headers=login["headers"])
    assert r.status_code == 401
    assert r.status_code != 500


@pytest.mark.case_id("TC-AUTH-026")
def test_profile_without_token(api):
    r = api.get("/auth/profile")
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_MISSING"


@pytest.mark.case_id("TC-AUTH-027")
def test_profile_with_fake_token(api):
    r = api.get("/auth/profile", headers={"Authorization": "Bearer abcdef123456"})
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_INVALID"


@pytest.mark.case_id("TC-AUTH-028")
def test_profile_with_bad_auth_scheme(api):
    r = api.get("/auth/profile", headers={"Authorization": "Basic xxx"})
    assert r.status_code == 401
    assert code_of(r) == "TOKEN_MISSING"


@pytest.mark.case_id("TC-AUTH-029")
def test_concurrent_wrong_password_still_locks(api):
    """并发错误登录不能绕过 5 次锁定（失败计数是读-改-写，必须同事务）。"""
    from concurrent.futures import ThreadPoolExecutor

    def bad_login(_):
        return api.post("/auth/login", json={"username": "tester", "password": "WrongPass1"})

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(bad_login, range(5)))
    assert all(r.status_code in (401, 423) for r in results)

    r = api.post("/auth/login", json={"username": "tester", "password": "Passw0rd1"})
    assert r.status_code == 423
    assert code_of(r) == "ACCOUNT_LOCKED"

@pytest.mark.case_id("TC-AUTH-030")
def test_concurrent_register_same_name(api):
    """10 个并发注册同名账号：只应成功 1 个，其余 409 USER_EXISTS，不能 500。"""
    from concurrent.futures import ThreadPoolExecutor

    def reg(_):
        return api.post("/auth/register", json={"username": "race_same", "password": "Passw0rd1"})

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(reg, range(10)))

    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 1, codes
    assert codes.count(500) == 0, codes
    for r in results:
        if r.status_code == 409:
            assert code_of(r) == "USER_EXISTS"

