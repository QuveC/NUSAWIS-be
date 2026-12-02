"""Pencabutan sesi, disimpan di Redis.

- `blacklist:{jti}`          token yang sudah logout (berlaku sampai token kedaluwarsa)
- `revoked_before:{user_id}` semua token user yang dibuat sebelum waktu ini dianggap
                             dicabut (dipakai saat user mengganti password)
"""

import time

import redis

from app.core.config import settings
from app.core.redis import get_redis, redis_unavailable


def _seconds_until(exp: int) -> int:
    return max(int(exp - time.time()), 1)


def revoke_token(payload: dict) -> None:
    """Logout: token ini tidak bisa dipakai lagi."""
    try:
        get_redis().set(f"blacklist:{payload['jti']}", "1", ex=_seconds_until(payload["exp"]))
    except redis.RedisError as exc:
        redis_unavailable(exc)


def revoke_all_user_tokens(user_id) -> None:
    """Keluarkan user dari semua perangkat (mis. setelah ganti password)."""
    try:
        get_redis().set(
            f"revoked_before:{user_id}",
            repr(time.time()),
            ex=settings.SESSION_EXPIRE_MINUTES * 60,
        )
    except redis.RedisError as exc:
        redis_unavailable(exc)


def is_token_revoked(payload: dict) -> bool:
    try:
        pipe = get_redis().pipeline(transaction=False)
        pipe.exists(f"blacklist:{payload['jti']}")
        pipe.get(f"revoked_before:{payload['sub']}")
        blacklisted, revoked_before = pipe.execute()
    except redis.RedisError as exc:
        redis_unavailable(exc)
        return False

    if blacklisted:
        return True
    return revoked_before is not None and float(payload["iat"]) < float(revoked_before)
