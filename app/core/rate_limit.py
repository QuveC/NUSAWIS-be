"""Pembatasan percobaan login (SDD 9.2: "percobaan login dibatasi").

Dua lapis:
1. Per IP   : maksimal LOGIN_RATE_LIMIT request login per LOGIN_RATE_WINDOW_SECONDS.
2. Per akun : gagal LOGIN_MAX_FAILED_ATTEMPTS kali -> akun dikunci LOGIN_LOCKOUT_SECONDS.
"""

import hashlib
import math
import time
import uuid

import redis
from fastapi import Request

from app.core.config import settings
from app.core.errors import TooManyRequests
from app.core.redis import get_redis, redis_unavailable


def get_client_ip(request: Request) -> str:
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip.strip()
    return request.client.host if request.client else "unknown"


# ---------------- Per IP (sliding window) ----------------


def _hit(key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    """Catat satu percobaan. Return (masih_boleh, detik_sampai_boleh_lagi)."""
    now = time.time()
    pipe = get_redis().pipeline(transaction=True)
    pipe.zremrangebyscore(key, 0, now - window_seconds)  # buang percobaan yang sudah lewat
    pipe.zadd(key, {f"{now}:{uuid.uuid4().hex}": now})
    pipe.zcard(key)
    pipe.zrange(key, 0, 0, withscores=True)
    pipe.expire(key, window_seconds)
    _, _, count, oldest, _ = pipe.execute()

    if count <= limit:
        return True, 0
    oldest_time = oldest[0][1] if oldest else now
    return False, math.ceil(oldest_time + window_seconds - now)


def limit_login_attempts(request: Request) -> None:
    """Dependency FastAPI untuk endpoint login."""
    key = f"rl:login:{get_client_ip(request)}"
    try:
        allowed, retry_after = _hit(key, settings.LOGIN_RATE_LIMIT, settings.LOGIN_RATE_WINDOW_SECONDS)
    except redis.RedisError as exc:
        redis_unavailable(exc)
        return
    if not allowed:
        raise TooManyRequests(
            f"Terlalu banyak percobaan login. Coba lagi dalam {retry_after} detik", retry_after
        )


# ---------------- Per akun (kunci sementara) ----------------


def _lockout_key(email: str) -> str:
    # Email di-hash supaya tidak tersimpan apa adanya di Redis.
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()
    return f"login_fail:{digest}"


def ensure_not_locked(email: str) -> None:
    key = _lockout_key(email)
    try:
        client = get_redis()
        attempts = client.get(key)
        if attempts is not None and int(attempts) >= settings.LOGIN_MAX_FAILED_ATTEMPTS:
            ttl = max(client.ttl(key), 1)
            raise TooManyRequests(
                f"Terlalu banyak percobaan login gagal. Akun dikunci sementara, "
                f"coba lagi dalam {ttl} detik",
                ttl,
            )
    except redis.RedisError as exc:
        redis_unavailable(exc)


def record_failed_login(email: str) -> None:
    key = _lockout_key(email)
    try:
        pipe = get_redis().pipeline(transaction=True)
        pipe.incr(key)
        pipe.expire(key, settings.LOGIN_LOCKOUT_SECONDS)
        pipe.execute()
    except redis.RedisError as exc:
        redis_unavailable(exc)


def reset_failed_logins(email: str) -> None:
    try:
        get_redis().delete(_lockout_key(email))
    except redis.RedisError as exc:
        redis_unavailable(exc)
