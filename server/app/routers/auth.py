"""账号模块：注册 / 登录 / 登出 / 个人信息"""

import re
import sqlite3

from fastapi import APIRouter, Header
from pydantic import BaseModel

from .. import faults
from ..db import db
from ..deps import ApiError, current_user
from ..security import expires_at, hash_password, iso, new_salt, new_token, now, verify

router = APIRouter(prefix="/auth", tags=["账号"])

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")
PASSWORD_RE = re.compile(r"^(?=.*[A-Za-z])(?=.*\d).{8,32}$")
MAX_FAIL = 5


class RegisterIn(BaseModel):
    username: str
    password: str


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/register", status_code=201)
def register(body: RegisterIn):
    if not USERNAME_RE.match(body.username):
        raise ApiError(400, "USERNAME_INVALID", "用户名需为 3-20 位字母、数字或下划线")
    if not faults.enabled("weak_password") and not PASSWORD_RE.match(body.password):
        raise ApiError(400, "PASSWORD_WEAK", "密码需 8-32 位且同时包含字母与数字")

    salt = new_salt()
    with db() as conn:
        # 先取写锁再查重：查重与插入必须在同一事务里，否则并发下两个请求都能查到「不存在」。
        conn.execute("BEGIN IMMEDIATE")
        try:
            exists = conn.execute("SELECT 1 FROM users WHERE username = ?",
                                  (body.username,)).fetchone()
            if exists:
                raise ApiError(409, "USER_EXISTS", "用户名已存在")
            cur = conn.execute(
                "INSERT INTO users(username, password_hash, salt, created_at) VALUES (?,?,?,?)",
                (body.username, hash_password(body.password, salt), salt, iso(now())),
            )
            uid = cur.lastrowid
            conn.execute("INSERT INTO players(user_id) VALUES (?)", (uid,))
            conn.execute("COMMIT")
        except sqlite3.IntegrityError:
            # 唯一约束兜底：哪怕查重被绕过，也不能把 500 抛给调用方
            conn.execute("ROLLBACK")
            raise ApiError(409, "USER_EXISTS", "用户名已存在")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"user_id": uid, "username": body.username}


@router.post("/login")
def login(body: LoginIn):
    with db() as conn:
        # 先取写锁再读：失败计数是「读-改-写」，不放在同一事务里会丢失更新，
        # 并发错误登录就能绕过 5 次锁定（BUG-006）。
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM users WHERE username = ?",
                               (body.username,)).fetchone()
            if not row:
                raise ApiError(401, "BAD_CREDENTIALS", "用户名或密码错误")
            if row["status"] == "locked":
                raise ApiError(423, "ACCOUNT_LOCKED", "连续失败次数过多，账号已锁定")

            if not verify(body.password, row["salt"], row["password_hash"]):
                fail = row["fail_count"] + 1
                status = "locked" if fail >= MAX_FAIL else "active"
                conn.execute("UPDATE users SET fail_count = ?, status = ? WHERE id = ?",
                             (fail, status, row["id"]))
                conn.execute("COMMIT")
                if status == "locked":
                    raise ApiError(423, "ACCOUNT_LOCKED", "连续失败次数过多，账号已锁定")
                raise ApiError(401, "BAD_CREDENTIALS", "用户名或密码错误")

            conn.execute("UPDATE users SET fail_count = 0 WHERE id = ?", (row["id"],))
            token = new_token()
            exp = expires_at()
            conn.execute("INSERT INTO tokens(token, user_id, expires_at) VALUES (?,?,?)",
                         (token, row["id"], exp))
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
    return {"token": token, "expires_at": exp, "user_id": row["id"], "username": row["username"]}


@router.post("/logout")
def logout(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    token = authorization.split(" ", 1)[1].strip()
    with db() as conn:
        conn.execute("UPDATE tokens SET revoked = 1 WHERE token = ? AND user_id = ?",
                     (token, user["id"]))
    return {"ok": True}


@router.get("/profile")
def profile(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    with db() as conn:
        row = conn.execute(
            "SELECT u.id, u.username, u.created_at, p.level, p.exp, p.gold "
            "FROM users u JOIN players p ON p.user_id = u.id WHERE u.id = ?",
            (user["id"],),
        ).fetchone()
    return dict(row)
