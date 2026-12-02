"""口令散列与 Token 签发。故意保持简单，不用第三方库，方便面试时逐行讲。"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

TOKEN_TTL_MINUTES = 120


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()


def new_salt() -> str:
    return secrets.token_hex(8)


def new_token() -> str:
    return secrets.token_urlsafe(24)


def expires_at() -> str:
    return iso(now() + timedelta(minutes=TOKEN_TTL_MINUTES))


def verify(password: str, salt: str, expected: str) -> bool:
    return hmac.compare_digest(hash_password(password, salt), expected)
