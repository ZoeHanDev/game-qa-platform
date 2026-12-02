"""SQLite 连接与建表。

设计原则：
- 每次请求独立连接，请求结束即关闭，避免并发下共享连接
- WAL 模式，支持并发读、串行写
- 所有业务表集中在这里建，seed 只负责灌初始数据
"""

import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.environ.get("GAMEQA_DB", os.path.join(os.path.dirname(__file__), "..", "data", "game.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt          TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'active',  -- active / locked
    fail_count    INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tokens (
    token      TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    revoked    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS players (
    user_id INTEGER PRIMARY KEY,
    level   INTEGER NOT NULL DEFAULT 1,
    exp     INTEGER NOT NULL DEFAULT 0,
    gold    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS items (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL,
    capacity INTEGER NOT NULL DEFAULT 50
);

CREATE TABLE IF NOT EXISTS inventory (
    user_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, item_id)
);

CREATE TABLE IF NOT EXISTS quests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    need_exp    INTEGER NOT NULL DEFAULT 0,
    reward_item INTEGER NOT NULL,
    reward_cnt  INTEGER NOT NULL DEFAULT 1,
    repeatable  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS player_quests (
    user_id    INTEGER NOT NULL,
    quest_id   INTEGER NOT NULL,
    state      TEXT NOT NULL DEFAULT 'idle',  -- idle / accepted / completed / claimed
    claim_cnt  INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, quest_id)
);

CREATE TABLE IF NOT EXISTS reward_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id   INTEGER NOT NULL,
    source    TEXT NOT NULL,      -- quest:1 / daily
    day       TEXT NOT NULL,
    amount    INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
