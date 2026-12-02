"""奖励模块：每日签到奖励，验证“每日只发一次”的幂等与跨天逻辑。"""

from fastapi import APIRouter, Header

from ..db import db
from ..deps import ApiError, current_user
from ..security import iso, now
from .inventory import add_item

router = APIRouter(prefix="/rewards", tags=["奖励"])

DAILY_GOLD = 100
DAILY_ITEM_ID = 2  # 金币袋


@router.post("/daily")
def daily(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    day = iso(now())[:10]
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        got = conn.execute(
            "SELECT id FROM reward_log WHERE user_id = ? AND source = 'daily' AND day = ?",
            (user["id"], day),
        ).fetchone()
        if got:
            conn.execute("ROLLBACK")
            raise ApiError(409, "REWARD_ALREADY_CLAIMED", "今日奖励已领取")
        add_item(conn, user["id"], DAILY_ITEM_ID, 1)
        conn.execute("UPDATE players SET gold = gold + ? WHERE user_id = ?",
                     (DAILY_GOLD, user["id"]))
        conn.execute(
            "INSERT INTO reward_log(user_id, source, day, amount, created_at) VALUES (?,?,?,?,?)",
            (user["id"], "daily", day, DAILY_GOLD, iso(now())),
        )
        conn.execute("COMMIT")
        gold = conn.execute("SELECT gold FROM players WHERE user_id = ?",
                            (user["id"],)).fetchone()["gold"]
    return {"gold": gold, "granted": DAILY_GOLD, "day": day}
