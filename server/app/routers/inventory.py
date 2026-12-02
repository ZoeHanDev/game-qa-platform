"""背包模块：容量、数量边界、道具增删。奖品最终都落到这里，所以容量校验很关键。"""

from fastapi import APIRouter, Header
from pydantic import BaseModel

from .. import faults
from ..db import db
from ..deps import ApiError, assert_self, current_user

router = APIRouter(prefix="/inventory", tags=["背包"])

BAG_CAPACITY = 50


class ItemIn(BaseModel):
    item_id: int
    count: int


def total_count(conn, user_id: int) -> int:
    row = conn.execute("SELECT COALESCE(SUM(count),0) AS n FROM inventory WHERE user_id = ?",
                       (user_id,)).fetchone()
    return int(row["n"])


def add_item(conn, user_id: int, item_id: int, count: int) -> int:
    """加道具并做容量校验，返回加完后的数量。奖品发放也走这里，保证只有一处规则。"""
    if count == 0:
        raise ApiError(400, "COUNT_INVALID", "数量不能为 0")
    if count < 0:
        raise ApiError(400, "COUNT_INVALID", "数量不能为负数")

    item = conn.execute("SELECT id, name FROM items WHERE id = ?", (item_id,)).fetchone()
    if not item:
        raise ApiError(404, "ITEM_NOT_FOUND", "道具不存在")

    current = total_count(conn, user_id)
    if not faults.enabled("overflow") and current + count > BAG_CAPACITY:
        raise ApiError(409, "BAG_FULL", "背包容量不足")

    conn.execute(
        "INSERT INTO inventory(user_id, item_id, count) VALUES (?,?,?) "
        "ON CONFLICT(user_id, item_id) DO UPDATE SET count = count + excluded.count",
        (user_id, item_id, count),
    )
    row = conn.execute("SELECT count FROM inventory WHERE user_id = ? AND item_id = ?",
                       (user_id, item_id)).fetchone()
    return int(row["count"])


@router.get("")
def list_inventory(user_id: int | None = None, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    assert_self(user, user_id)
    target = user_id or user["id"]
    with db() as conn:
        rows = conn.execute(
            "SELECT i.item_id, it.name, i.count FROM inventory i "
            "JOIN items it ON it.id = i.item_id WHERE i.user_id = ? ORDER BY i.item_id",
            (target,),
        ).fetchall()
        used = total_count(conn, target)
    return {"user_id": target, "capacity": BAG_CAPACITY, "used": used,
            "items": [dict(r) for r in rows]}


@router.post("/items")
def add(body: ItemIn, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        left = add_item(conn, user["id"], body.item_id, body.count)
        conn.execute("COMMIT")
    return {"item_id": body.item_id, "count": left}


@router.post("/use")
def use(body: ItemIn, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    if body.count <= 0:
        raise ApiError(400, "COUNT_INVALID", "使用数量必须为正整数")
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT count FROM inventory WHERE user_id = ? AND item_id = ?",
                           (user["id"], body.item_id)).fetchone()
        if not row or row["count"] < body.count:
            conn.execute("ROLLBACK")
            raise ApiError(409, "ITEM_NOT_ENOUGH", "道具数量不足")
        left = row["count"] - body.count
        if left == 0:
            conn.execute("DELETE FROM inventory WHERE user_id = ? AND item_id = ?",
                         (user["id"], body.item_id))
        else:
            conn.execute("UPDATE inventory SET count = ? WHERE user_id = ? AND item_id = ?",
                         (left, user["id"], body.item_id))
        conn.execute("COMMIT")
    return {"item_id": body.item_id, "count": left}


@router.delete("/items/{item_id}")
def discard(item_id: int, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    with db() as conn:
        cur = conn.execute("DELETE FROM inventory WHERE user_id = ? AND item_id = ?",
                           (user["id"], item_id))
    if cur.rowcount == 0:
        raise ApiError(404, "ITEM_NOT_FOUND", "背包中没有该道具")
    return {"ok": True}
