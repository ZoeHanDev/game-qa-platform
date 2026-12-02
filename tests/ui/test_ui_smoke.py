"""UI 冒烟用例：TC-UI-001 ~ TC-UI-003

只覆盖三条最关键的端到端路径（登录 → 全链路领奖 → 重复领奖报错），
UI 不追求覆盖率，接口自动化才是主菜。
"""

import pytest

pytest.importorskip("playwright", reason="未安装 playwright，跳过 UI 冒烟")

TID = "[data-testid='{}']"


def login(page, base_url):
    page.goto(base_url + "/ui/")
    page.fill(TID.format("username"), "tester")
    page.fill(TID.format("password"), "Passw0rd1")
    page.click(TID.format("login-btn"))
    page.wait_for_selector(TID.format("player-level"))
    page.wait_for_function(
        "() => document.querySelector(\"[data-testid='player-level']\").textContent.trim() !== '-'"
    )


def wait_state(page, quest_id, text):
    page.wait_for_function(
        "(args) => {"
        "  const el = document.querySelector(`[data-testid='quest-${args.id}-state']`);"
        "  return el && el.textContent.trim() === args.text;"
        "}",
        arg={"id": quest_id, "text": text},
    )


@pytest.mark.case_id("TC-UI-001")
def test_login_shows_player_and_quests(page, base_url):
    login(page, base_url)

    assert page.text_content(TID.format("player-level")).strip() == "Lv.1"
    assert page.text_content(TID.format("player-gold")).strip() == "0"
    assert page.text_content(TID.format("bag-summary")).strip() == "已用 0 / 50"
    assert page.locator(".quest").count() == 3
    for qid in (1, 2, 3):
        assert page.locator("[data-testid='quest-%d-state']" % qid).text_content().strip() == "未接取"


@pytest.mark.case_id("TC-UI-002")
def test_claim_reward_updates_bag(page, base_url):
    login(page, base_url)

    page.click(TID.format("quest-1-accept"))
    wait_state(page, 1, "进行中")
    page.click(TID.format("quest-1-complete"))
    wait_state(page, 1, "待领奖")
    page.click(TID.format("quest-1-claim"))
    wait_state(page, 1, "已完成")

    assert "领取成功" in page.text_content(TID.format("toast"))
    item = page.locator(TID.format("bag-item-1"))
    item.wait_for()
    assert "× 2" in item.text_content()
    assert page.text_content(TID.format("bag-summary")).strip() == "已用 2 / 50"


@pytest.mark.case_id("TC-UI-003")
def test_duplicate_claim_shows_error(page, base_url):
    login(page, base_url)

    page.click(TID.format("quest-1-accept"))
    wait_state(page, 1, "进行中")
    page.click(TID.format("quest-1-complete"))
    wait_state(page, 1, "待领奖")
    page.click(TID.format("quest-1-claim"))
    wait_state(page, 1, "已完成")

    page.click(TID.format("quest-1-claim"))
    page.wait_for_function(
        "() => document.querySelector(\"[data-testid='toast']\").className.includes('err')"
    )
    toast = page.text_content(TID.format("toast"))
    assert "已领取" in toast
    assert "REWARD_ALREADY_CLAIMED" in toast
    # 背包没有被重复发放
    assert "× 2" in page.text_content(TID.format("bag-item-1"))
