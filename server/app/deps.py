"""鉴权依赖与统一错误格式。

统一错误体：{"code": "...", "message": "..."}，前端/测试脚本只需按 code 断言，
不要把中文提示文案写进断言里——文案会改，code 不会。
"""

from typing import Optional

from fastapi import Header, HTTPException

from . import faults
from .db import db
from .security import now


class ApiError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(status_code=status_code, detail={"code": code, "message": message})


def _load_token(conn, token: str):
    row = conn.execute(
        "SELECT token, user_id, expires_at, revoked FROM tokens WHERE token = ?", (token,)
    ).fetchone()
    return row


def current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    with db() as conn:
        if token:
            row = _load_token(conn, token)
            if row and not row["revoked"]:
                expired = row["expires_at"] <= now().isoformat()
                if faults.enabled("token_expired") or expired:
                    raise ApiError(401, "TOKEN_EXPIRED", "登录态已失效，请重新登录")
                user = conn.execute(
                    "SELECT id, username, status FROM users WHERE id = ?", (row["user_id"],)
                ).fetchone()
                if user and user["status"] == "locked":
                    raise ApiError(403, "ACCOUNT_LOCKED", "账号已锁定")
                if user:
                    return {"id": user["id"], "username": user["username"]}

        # 缺陷开关：鉴权被绕过——没有 Token 也放行，用 1 号用户兜底
        if faults.enabled("no_auth"):
            user = conn.execute("SELECT id, username FROM users WHERE id = 1").fetchone()
            if user:
                return {"id": user["id"], "username": user["username"]}

    if not token:
        raise ApiError(401, "TOKEN_MISSING", "缺少访问令牌")
    raise ApiError(401, "TOKEN_INVALID", "令牌无效")


def assert_self(user: dict, user_id: Optional[int]) -> None:
    """校验只能操作自己的数据；no_auth 开关打开时故意放行，用于演示越权缺陷。"""
    if user_id is None or user_id == user["id"]:
        return
    if faults.enabled("no_auth"):
        return
    raise ApiError(403, "FORBIDDEN", "无权访问其他玩家的数据")
