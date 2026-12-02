"""pytest 全局夹具。

设计要点（面试会被问到的三个）：
1. 测试自己拉起被测服务，不依赖“你先手动开个服务”，保证 clone 下来就能跑。
2. 每条用例前调用 /_reset，环境干净、可重复执行；不允许用例之间靠执行顺序传递状态。
3. 用例通过 marker 绑定 case_id，执行结果能回写到测试用例表，报告与用例表一一对应。
"""

import json
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = ROOT / "server"
REPORT_DIR = ROOT / "docs"
CASE_RESULTS: dict[str, dict] = {}

sys.path.insert(0, str(Path(__file__).resolve().parent))

# 测试函数 → 用例编号。一个参数化函数覆盖多条用例时在这里写全，
# 保证“用例表标记可自动化”的每一条都真的有脚本在对它负责。
CASE_MAP = {
    # 账号
    "test_register_success": ["TC-AUTH-001"],
    "test_register_duplicate": ["TC-AUTH-002"],
    "test_username_length_boundary": ["TC-AUTH-003", "TC-AUTH-004", "TC-AUTH-005",
                                      "TC-AUTH-006"],
    "test_username_invalid_chars": ["TC-AUTH-007", "TC-AUTH-008"],
    "test_password_strength": ["TC-AUTH-009", "TC-AUTH-010", "TC-AUTH-011", "TC-AUTH-012"],
    "test_password_too_long": ["TC-AUTH-013"],
    "test_register_missing_field": ["TC-AUTH-014"],
    "test_register_creates_player": ["TC-AUTH-015"],
    "test_login_success": ["TC-AUTH-016"],
    "test_login_uniform_error": ["TC-AUTH-017"],
    "test_four_failures_then_success": ["TC-AUTH-018"],
    "test_account_locked_after_five_failures": ["TC-AUTH-019"],
    "test_locked_account_recovers_after_reset": ["TC-AUTH-020"],
    "test_token_grants_access": ["TC-AUTH-021"],
    "test_multi_login_tokens_both_valid": ["TC-AUTH-022"],
    "test_token_ttl_is_120_minutes": ["TC-AUTH-023"],
    "test_logout_invalidates_token": ["TC-AUTH-024"],
    "test_logout_twice": ["TC-AUTH-025"],
    "test_profile_without_token": ["TC-AUTH-026"],
    "test_profile_with_fake_token": ["TC-AUTH-027"],
    "test_profile_with_bad_auth_scheme": ["TC-AUTH-028"],
    # 角色
    "test_player_initial": ["TC-PLY-001"],
    "test_exp_boundaries": ["TC-PLY-002", "TC-PLY-003", "TC-PLY-004", "TC-PLY-005",
                            "TC-PLY-008"],
    "test_exp_non_positive_rejected": ["TC-PLY-006", "TC-PLY-007"],
    "test_exp_over_single_limit": ["TC-PLY-009"],
    "test_exp_type_invalid": ["TC-PLY-010"],
    "test_level_cap_at_60": ["TC-PLY-011"],
    "test_no_overflow_at_max_level": ["TC-PLY-012"],
    "test_concurrent_exp_no_lost_update": ["TC-PLY-013"],
    "test_player_requires_token": ["TC-PLY-014"],
    "test_player_returns_own_data_only": ["TC-PLY-015"],
    # 任务
    "test_quest_list_initial": ["TC-QST-001"],
    "test_accept_success": ["TC-QST-002"],
    "test_accept_twice": ["TC-QST-003"],
    "test_accept_claimed_non_repeatable": ["TC-QST-004"],
    "test_accept_unknown_quest": ["TC-QST-005"],
    "test_accept_bad_id_type": ["TC-QST-006"],
    "test_accept_requires_token": ["TC-QST-007"],
    "test_complete_success": ["TC-QST-008"],
    "test_complete_without_enough_level": ["TC-QST-009"],
    "test_complete_without_accept": ["TC-QST-010"],
    "test_complete_twice": ["TC-QST-011"],
    "test_complete_level_boundary": ["TC-QST-012", "TC-QST-013"],
    "test_claim_success": ["TC-QST-014"],
    "test_claim_twice_rejected": ["TC-QST-015"],
    "test_claim_before_complete": ["TC-QST-016"],
    "test_claim_without_accept": ["TC-QST-017"],
    "test_concurrent_claim_only_one_wins": ["TC-QST-018"],
    "test_reward_log_written": ["TC-QST-019"],
    "test_claim_bag_capacity_boundary": ["TC-QST-020", "TC-QST-021"],
    "test_repeatable_quest_cycle": ["TC-QST-022", "TC-QST-023"],
    "test_state_machine_order": ["TC-QST-024"],
    "test_skip_accept_illegal": ["TC-QST-025"],
    "test_players_isolated": ["TC-QST-026"],
    "test_accept_ignores_foreign_user_id": ["TC-QST-027"],
    "test_bag_and_claim_consistent": ["TC-QST-028"],
    "test_quest_list_response_time": ["TC-QST-030"],
    # 背包
    "test_empty_bag": ["TC-INV-001"],
    "test_add_item": ["TC-INV-002"],
    "test_add_same_item_stacks": ["TC-INV-003"],
    "test_add_invalid_count": ["TC-INV-004"],
    "test_add_unknown_item": ["TC-INV-005"],
    "test_capacity_boundary": ["TC-INV-006", "TC-INV-007"],
    "test_add_batch_over_capacity": ["TC-INV-008"],
    "test_capacity_counts_total_not_slots": ["TC-INV-009"],
    "test_use_item": ["TC-INV-010"],
    "test_use_all_removes_item": ["TC-INV-011"],
    "test_use_more_than_owned": ["TC-INV-012"],
    "test_use_missing_item": ["TC-INV-013"],
    "test_use_invalid_count": ["TC-INV-014"],
    "test_discard_item": ["TC-INV-015"],
    "test_discard_missing_item": ["TC-INV-016"],
    "test_forbidden_cross_user_query": ["TC-INV-017"],
    "test_inventory_requires_token": ["TC-INV-018"],
    "test_concurrent_add_never_exceeds_capacity": ["TC-INV-019"],
    "test_concurrent_use_no_negative_stock": ["TC-INV-020"],
    "test_add_then_query_consistent": ["TC-INV-021"],
    "test_item_id_type_error": ["TC-INV-022"],
    "test_float_count_rejected": ["TC-INV-023", "TC-INV-024"],

    # 界面冒烟（Playwright，见 tests/ui）
    "test_login_shows_player_and_quests": ["TC-UI-001"],
    "test_claim_reward_updates_bag": ["TC-UI-002"],
    "test_duplicate_claim_shows_error": ["TC-UI-003"],

    # 并发类（BUG-006 / BUG-007 回归）
    "test_concurrent_wrong_password_still_locks": ["TC-AUTH-029"],
    "test_concurrent_register_same_name": ["TC-AUTH-030"],
    # 奖励
    "test_daily_reward_first_claim": ["TC-RWD-001"],
    "test_daily_reward_twice": ["TC-RWD-002"],
    "test_daily_reward_concurrent": ["TC-RWD-003"],
    "test_daily_reward_bag_full": ["TC-RWD-005"],
    "test_daily_reward_requires_token": ["TC-RWD-006"],
    "test_daily_reward_per_user": ["TC-RWD-008"],
    # 鉴权
    "test_logout_blocks_all_protected": ["TC-AUT-001"],
    "test_token_expired_fault": ["TC-AUT-002"],
    "test_no_auth_fault_lets_anonymous_in": ["TC-AUT-003"],
    "test_error_body_contract": ["TC-AUT-004", "TC-AUT-005"],
    "test_no_stacktrace_leak": ["TC-AUT-006"],
    "test_sql_injection_username": ["TC-AUT-007"],
    # 故障注入
    "test_fault_duplicate_claim": ["TC-FLT-001"],
    "test_fault_race_claim": ["TC-FLT-002"],
    "test_fault_negative_reward": ["TC-FLT-003"],
    "test_fault_overflow": ["TC-FLT-004"],
    "test_fault_weak_password": ["TC-FLT-005"],
    "test_fault_unbounded_exp": ["TC-FLT-006"],
    "test_fault_unknown_name": ["TC-FLT-007"],
    "test_reset_clears_faults_and_data": ["TC-FLT-008"],
}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ApiClient:
    """极薄的一层封装：只做 URL 拼接与超时，断言全部留在用例里。"""

    def __init__(self, base: str):
        self.base = base
        self.session = requests.Session()

    def request(self, method: str, path: str, **kwargs):
        return self.session.request(method, self.base + path, timeout=20, **kwargs)

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def delete(self, path, **kwargs):
        return self.request("DELETE", path, **kwargs)


@pytest.fixture(scope="session")
def base_url():
    port = _free_port()
    db_path = ROOT / "server" / "data" / "test_run.db"
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db_path) + suffix)
        if p.exists():
            p.unlink()

    env = os.environ.copy()
    env["GAMEQA_DB"] = str(db_path)
    env["PYTHONPATH"] = str(SERVER_DIR)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port),
         "--log-level", "warning"],
        cwd=str(SERVER_DIR), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if requests.get(url + "/health", timeout=0.5).status_code == 200:
                break
        except requests.RequestException:
            time.sleep(0.25)
    else:
        proc.terminate()
        raise RuntimeError("被测服务启动失败")

    yield url
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="session")
def api(base_url):
    return ApiClient(base_url + "/api/v1")


@pytest.fixture(autouse=True)
def clean_state(api):
    """每条用例前重置数据并关闭全部故障开关。"""
    assert api.post("/_reset").status_code == 200
    yield


def _register(api, prefix="u"):
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    r = api.post("/auth/register", json={"username": name, "password": "Passw0rd1"})
    assert r.status_code == 201, r.text
    r = api.post("/auth/login", json={"username": name, "password": "Passw0rd1"})
    assert r.status_code == 200, r.text
    body = r.json()
    return {"username": name, "token": body["token"], "id": body["user_id"],
            "headers": {"Authorization": f"Bearer {body['token']}"}}


@pytest.fixture
def user(api):
    return _register(api, "qa")


@pytest.fixture
def user2(api):
    return _register(api, "qb")


@pytest.fixture
def login(api):
    """登录预置账号 tester（id 固定为 1）。"""
    r = api.post("/auth/login", json={"username": "tester", "password": "Passw0rd1"})
    assert r.status_code == 200
    body = r.json()
    return {"username": "tester", "token": body["token"], "id": body["user_id"],
            "headers": {"Authorization": f"Bearer {body['token']}"}}


@pytest.fixture
def fault(api):
    """上下文管理器：临时打开故障开关，退出时自动关闭。"""
    opened = []

    class Fault:
        def on(self, name):
            r = api.post(f"/_faults/{name}", json={"enabled": True})
            assert r.status_code == 200, r.text
            opened.append(name)

        def off(self, name):
            api.post(f"/_faults/{name}", json={"enabled": False})
            if name in opened:
                opened.remove(name)

    f = Fault()
    yield f
    for name in opened:
        api.post(f"/_faults/{name}", json={"enabled": False})


def add_item(api, user, item_id=1, count=1):
    return api.post("/inventory/items", json={"item_id": item_id, "count": count},
                    headers=user["headers"])


def add_exp(api, user, amount):
    return api.post("/player/exp", json={"amount": amount}, headers=user["headers"])


def complete_quest(api, user, quest_id=2, need_level=1):
    """把任务推到 completed 状态，供领奖类用例复用。"""
    api.post(f"/quests/{quest_id}/accept", headers=user["headers"])
    if need_level > 1:
        add_exp(api, user, (need_level - 1) * 100)
    return api.post(f"/quests/{quest_id}/complete", headers=user["headers"])


def pytest_collection_modifyitems(config, items):
    """收集期校验：标记的用例 ID 必须落在 CASE_MAP 里，避免标记与映射各说各话。"""
    bad = []
    for item in items:
        base = getattr(item, "originalname", item.name)
        mapped = CASE_MAP.get(base)
        if not mapped:
            continue
        marks = [m.args[0] for m in item.iter_markers(name="case_id") if m.args]
        if not set(marks) <= set(mapped):
            bad.append(f"{base}: 标记 {marks} 不在映射 {mapped} 中")
    if bad:
        raise pytest.UsageError("用例标记与 CASE_MAP 不一致：\n" + "\n".join(bad))


def pytest_runtest_makereport(item, call):
    if call.when != "call":
        return
    base_name = getattr(item, "originalname", item.name)
    ids = CASE_MAP.get(base_name)
    if not ids:
        ids = [m.args[0] for m in item.iter_markers(name="case_id") if m.args]
    if not ids:
        return
    failed = call.excinfo is not None
    for case_id in ids:
        CASE_RESULTS[case_id] = {
            "status": "失败" if failed else "通过",
            "test": item.name,
            "duration": round(call.duration, 3),
            "message": "" if not failed else str(call.excinfo.value)[:300],
        }


def pytest_sessionfinish(session, exitstatus):
    if not CASE_RESULTS:
        return
    REPORT_DIR.mkdir(exist_ok=True)
    out = REPORT_DIR / "execution.json"
    # 只写本次运行的结果：不做历史合并，避免「这次没跑却显示通过」。
    out.write_text(json.dumps(CASE_RESULTS, ensure_ascii=False, indent=1), encoding="utf-8")
    passed = sum(1 for r in CASE_RESULTS.values() if r["status"] == "通过")
    print(f"\n[执行结果] 本次运行 {len(CASE_RESULTS)} 条，通过 {passed}，失败 {len(CASE_RESULTS) - passed}")
    print("[执行结果] 未在本次运行的用例不会写入，统计时一律按「未执行」处理")
    print(f"[执行结果] 明细已写入 {out}")
