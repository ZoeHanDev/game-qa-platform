"""初始数据与一键重置。

reset() 会清空业务数据并重新灌入固定数据集，
保证每条用例开跑前的环境是干净的——这是自动化可重复执行的前提。
"""

from .db import db, init_db
from .security import hash_password, iso, new_salt, now

ITEMS = [
    (1, "回复药水", 99),
    (2, "金币袋", 99),
    (3, "稀有矿石", 99),
]

QUESTS = [
    (1, "新手引导：登录游戏", 0, 1, 2, 0),
    (2, "击杀 10 只野怪", 50, 2, 1, 0),
    (3, "每日副本挑战", 100, 3, 1, 1),
]


def seed_base(conn) -> None:
    for iid, name, cap in ITEMS:
        conn.execute("INSERT OR REPLACE INTO items(id, name, capacity) VALUES (?,?,?)",
                     (iid, name, cap))
    for qid, title, need, item, cnt, rep in QUESTS:
        conn.execute(
            "INSERT OR REPLACE INTO quests(id, title, need_exp, reward_item, reward_cnt, repeatable) "
            "VALUES (?,?,?,?,?,?)",
            (qid, title, need, item, cnt, rep),
        )


def create_user(conn, username: str, password: str) -> int:
    salt = new_salt()
    cur = conn.execute(
        "INSERT INTO users(username, password_hash, salt, created_at) VALUES (?,?,?,?)",
        (username, hash_password(password, salt), salt, iso(now())),
    )
    uid = cur.lastrowid
    conn.execute("INSERT INTO players(user_id, level, exp, gold) VALUES (?,?,?,?)",
                 (uid, 1, 0, 0))
    return uid


def reset() -> dict:
    init_db()
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for table in ("tokens", "inventory", "player_quests", "reward_log", "players", "users",
                      "quests", "items"):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM sqlite_sequence")
        seed_base(conn)
        create_user(conn, "tester", "Passw0rd1")
        create_user(conn, "tester2", "Passw0rd2")
        conn.execute("COMMIT")
    return {"ok": True, "users": ["tester", "tester2"]}


if __name__ == "__main__":
    print(reset())
