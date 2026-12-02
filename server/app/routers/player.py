"""角色模块：等级 / 经验值。数值上限是测试重点（边界值、溢出）。"""

from fastapi import APIRouter, Header
from pydantic import BaseModel

from .. import faults
from ..db import db
from ..deps import ApiError, current_user

router = APIRouter(prefix="/player", tags=["角色"])

MAX_LEVEL = 60
EXP_PER_LEVEL = 100
EXP_CAP = 999_999


class ExpIn(BaseModel):
    amount: int


@router.get("")
def get_player(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    with db() as conn:
        row = conn.execute("SELECT level, exp, gold FROM players WHERE user_id = ?",
                           (user["id"],)).fetchone()
    return {"user_id": user["id"], "level": row["level"], "exp": row["exp"], "gold": row["gold"]}


@router.post("/exp")
def add_exp(body: ExpIn, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    if body.amount <= 0:
        raise ApiError(400, "EXP_AMOUNT_INVALID", "经验值必须为正整数")
    if body.amount > 1000:
        raise ApiError(400, "EXP_AMOUNT_TOO_LARGE", "单次增加经验不得超过 1000")

    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT level, exp FROM players WHERE user_id = ?",
                           (user["id"],)).fetchone()
        level, exp = row["level"], row["exp"] + body.amount

        if faults.enabled("unbounded_exp"):
            # 缺陷开关：不做上限与封顶校验，经验可无限累加、等级可突破 60
            level += exp // EXP_PER_LEVEL
            exp = exp % EXP_PER_LEVEL
        else:
            if exp > EXP_CAP:
                exp = EXP_CAP
            while exp >= EXP_PER_LEVEL and level < MAX_LEVEL:
                exp -= EXP_PER_LEVEL
                level += 1
            if level >= MAX_LEVEL:
                level = MAX_LEVEL
                exp = 0

        conn.execute("UPDATE players SET level = ?, exp = ? WHERE user_id = ?",
                     (level, exp, user["id"]))
        conn.execute("COMMIT")
    return {"level": level, "exp": exp}
