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
from .player import EXP_PER_LEVEL, MAX_LEVEL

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
            result.append({"id": q["id"], "title": q["title"], "need_exp": q["need_exp"],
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
        player = conn.execute("SELECT level, exp FROM players WHERE user_id = ?",
                              (user["id"],)).fetchone()
        # 完成条件：当前等级经验达到任务要求（need_exp）
        if player["exp"] < q["need_exp"]:
            raise ApiError(409, "QUEST_CONDITION_UNMET", "任务条件未满足：经验值不足")
        conn.execute("BEGIN IMMEDIATE")
        _upsert_state(conn, user["id"], quest_id, "completed")
        exp = player["exp"] - q["need_exp"]
        level = player["level"]
        while exp >= EXP_PER_LEVEL and level < MAX_LEVEL:
            exp -= EXP_PER_LEVEL
            level += 1
        conn.execute("UPDATE players SET level = ?, exp = ? WHERE user_id = ?",
                     (level, exp, user["id"]))
        conn.execute("COMMIT")
    return {"quest_id": quest_id, "state": "completed", "level": level, "exp": exp}


@router.post("/{quest_id}/claim")
def claim(quest_id: int, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    with db() as conn:
        q = _quest(conn, quest_id)
        state, cnt = _state(conn, user["id"], quest_id)
        if state == "claimed" and not faults.enabled("duplicate_claim"):
            raise ApiError(409, "REWARD_ALREADY_CLAIMED", "奖励已领取，请勿重复领取")
        if state != "completed" and not (faults.enabled("duplicate_claim") and state == "claimed"):
            raise ApiError(409, "QUEST_STATE_CONFLICT", "任务未完成，无法领奖")

        if faults.enabled("race_claim"):
            # 缺陷开关：读状态与写库之间留出竞争窗口，模拟并发下重复发奖
            time.sleep(0.3)

        amount = q["reward_cnt"]
        if faults.enabled("negative_reward") and amount > 0:
            amount = -amount  # 缺陷开关：负数奖励，领取后反而扣道具

        conn.execute("BEGIN IMMEDIATE")
        try:
            if amount < 0:
                row = conn.execute(
                    "SELECT count FROM inventory WHERE user_id = ? AND item_id = ?",
                    (user["id"], q["reward_item"]),
                ).fetchone()
                have = int(row["count"]) if row else 0
                conn.execute(
                    "INSERT INTO inventory(user_id, item_id, count) VALUES (?,?,?) "
                    "ON CONFLICT(user_id, item_id) DO UPDATE SET count = excluded.count",
                    (user["id"], q["reward_item"], max(have + amount, 0)),
                )
            else:
                add_item(conn, user["id"], q["reward_item"], amount)

            _upsert_state(conn, user["id"], quest_id, "claimed", cnt + 1)
            conn.execute(
                "INSERT INTO reward_log(user_id, source, day, amount, created_at) "
                "VALUES (?,?,?,?,?)",
                (user["id"], f"quest:{quest_id}", iso(now())[:10], amount, iso(now())),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"quest_id": quest_id, "granted": amount, "claim_count": cnt + 1}
