"""任务模块：接取 → 完成 → 领奖，重点验证状态机与领奖幂等。

状态机：idle → accepted → completed → claimed
只有 completed 状态可领奖；claim_cnt 记录领取次数，正常只允许 1 次。
"""

import time

from fastapi import APIRouter, Header
from pydantic import BaseModel

from .. import faults
from ..db import db
from ..deps import ApiError, current_user
from ..security import iso, now
from .inventory import add_item

router = APIRouter(prefix="/quests", tags=["任务"])


class ExpReq(BaseModel):
    pass


def _state(conn, user_id: int, quest_id: int):
    row = conn.execute(
        "SELECT state, claim_cnt FROM player_quests WHERE user_id = ? AND quest_id = ?",
        (user_id, quest_id),
    ).fetchone()
    return (row["state"], row["claim_cnt"]) if row else ("idle", 0)


def _upsert_state(conn, user_id: int, quest_id: int, state: str, claim_cnt: int | None = None):
    conn.execute(
        "INSERT INTO player_quests(user_id, quest_id, state, claim_cnt, updated_at) "
        "VALUES (?,?,?,?,?) ON CONFLICT(user_id, quest_id) DO UPDATE SET "
        "state = excluded.state, "
        "claim_cnt = COALESCE(?, player_quests.claim_cnt), "
        "updated_at = excluded.updated_at",
        (user_id, quest_id, state, claim_cnt if claim_cnt is not None else 0, iso(now()),
         claim_cnt),
    )


def _quest(conn, quest_id: int):
    row = conn.execute("SELECT * FROM quests WHERE id = ?", (quest_id,)).fetchone()
    if not row:
        raise ApiError(404, "QUEST_NOT_FOUND", "任务不存在")
    return row


@router.get("")
def list_quests(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    with db() as conn:
        rows = conn.execute("SELECT * FROM quests ORDER BY id").fetchall()
        result = []
        for q in rows:
            state, cnt = _state(conn, user["id"], q["id"])
            result.append({"id": q["id"], "title": q["title"], "need_level": q["need_level"],
                           "reward": {"item_id": q["reward_item"], "count": q["reward_cnt"]},
                           "state": state, "claim_count": cnt})
    return {"quests": result}


@router.post("/{quest_id}/accept")
def accept(quest_id: int, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    with db() as conn:
        q = _quest(conn, quest_id)
        state, _ = _state(conn, user["id"], quest_id)
        if state in ("accepted", "completed"):
            raise ApiError(409, "QUEST_STATE_CONFLICT", "任务已接取，请勿重复接取")
        if state == "claimed" and not q["repeatable"]:
            raise ApiError(409, "QUEST_STATE_CONFLICT", "任务已完成，不可重复接取")
        conn.execute("BEGIN IMMEDIATE")
        _upsert_state(conn, user["id"], quest_id, "accepted")
        conn.execute("COMMIT")
    return {"quest_id": quest_id, "state": "accepted"}


@router.post("/{quest_id}/complete")
def complete(quest_id: int, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    with db() as conn:
        q = _quest(conn, quest_id)
        state, _ = _state(conn, user["id"], quest_id)
        if state != "accepted":
            raise ApiError(409, "QUEST_STATE_CONFLICT", "任务未接取或已完成")
        player = conn.execute("SELECT level FROM players WHERE user_id = ?",
                              (user["id"],)).fetchone()
        # 完成条件：角色等级达到任务要求（等级门槛，不消耗经验）
        if player["level"] < q["need_level"]:
            raise ApiError(409, "QUEST_CONDITION_UNMET",
                           f"任务条件未满足：需要 {q['need_level']} 级")
        conn.execute("BEGIN IMMEDIATE")
        _upsert_state(conn, user["id"], quest_id, "completed")
        conn.execute("COMMIT")
    return {"quest_id": quest_id, "state": "completed", "level": player["level"]}


@router.post("/{quest_id}/claim")
def claim(quest_id: int, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    if faults.enabled("race_claim"):
        return _claim_unsafe(user["id"], quest_id)
    return _claim_safe(user["id"], quest_id)


def _grant(conn, user_id: int, quest_id: int, q, amount: int, next_cnt: int) -> None:
    if amount < 0:
        row = conn.execute("SELECT count FROM inventory WHERE user_id = ? AND item_id = ?",
                           (user_id, q["reward_item"])).fetchone()
        have = int(row["count"]) if row else 0
        conn.execute(
            "INSERT INTO inventory(user_id, item_id, count) VALUES (?,?,?) "
            "ON CONFLICT(user_id, item_id) DO UPDATE SET count = excluded.count",
            (user_id, q["reward_item"], max(have + amount, 0)),
        )
    else:
        add_item(conn, user_id, q["reward_item"], amount)

    _upsert_state(conn, user_id, quest_id, "claimed", next_cnt)
    conn.execute(
        "INSERT INTO reward_log(user_id, source, day, amount, created_at) VALUES (?,?,?,?,?)",
        (user_id, f"quest:{quest_id}", iso(now())[:10], amount, iso(now())),
    )


def _claim_safe(user_id: int, quest_id: int):
    """修复后的实现：先取写锁，再读状态，检查与写入在同一事务内。"""
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            q = _quest(conn, quest_id)
            state, cnt = _state(conn, user_id, quest_id)
            if state == "claimed" and cnt >= 1 and not faults.enabled("duplicate_claim"):
                raise ApiError(409, "REWARD_ALREADY_CLAIMED", "奖励已领取，请勿重复领取")
            if state != "completed" and not faults.enabled("duplicate_claim"):
                raise ApiError(409, "QUEST_STATE_CONFLICT", "任务未完成，无法领奖")
            amount = q["reward_cnt"]
            if faults.enabled("negative_reward") and amount > 0:
                amount = -amount
            _grant(conn, user_id, quest_id, q, amount, cnt + 1)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"quest_id": quest_id, "granted": amount, "claim_count": cnt + 1}


def _claim_unsafe(user_id: int, quest_id: int):
    """缺陷版本（race_claim 开关打开时启用）：读状态在事务外，中间还有耗时操作。

    典型线上事故形态：检查与发奖不在同一把锁里，并发请求同时通过校验。
    """
    with db() as conn:
        q = _quest(conn, quest_id)
        state, cnt = _state(conn, user_id, quest_id)
        if state == "claimed" and not faults.enabled("duplicate_claim"):
            raise ApiError(409, "REWARD_ALREADY_CLAIMED", "奖励已领取，请勿重复领取")
        if state != "completed":
            raise ApiError(409, "QUEST_STATE_CONFLICT", "任务未完成，无法领奖")

    time.sleep(0.3)  # 竞争窗口

    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            amount = q["reward_cnt"]
            _grant(conn, user_id, quest_id, q, amount, cnt + 1)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"quest_id": quest_id, "granted": amount, "claim_count": cnt + 1}
