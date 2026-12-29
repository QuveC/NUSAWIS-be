import json
import logging
import random
import time
from collections.abc import Callable
from typing import Any

import redis

from app.core.config import settings
from app.core.redis import get_redis

logger = logging.getLogger(__name__)


# ---------------- Get / set sederhana ----------------


def cache_get(key: str) -> Any | None:
    try:
        raw = get_redis().get(key)
        return json.loads(raw) if raw is not None else None
    except (redis.RedisError, ValueError) as exc:
        logger.warning("Cache GET gagal (%s): %s", key, exc)
        return None


def cache_set(key: str, value: Any, ttl: int) -> None:
    try:
        get_redis().set(key, json.dumps(value), ex=ttl)
    except redis.RedisError as exc:
        logger.warning("Cache SET gagal (%s): %s", key, exc)


def cache_delete(*keys: str) -> None:
    try:
        if keys:
            get_redis().delete(*keys)
    except redis.RedisError as exc:
        logger.warning("Cache DELETE gagal (%s): %s", keys, exc)


# ---------------- Namespace ber-versi ----------------


def namespaced_key(namespace: str, *parts: str) -> str:
    try:
        version = get_redis().get(f"cache:{namespace}:ver") or "0"
    except redis.RedisError:
        version = "0"
    return f"cache:{namespace}:v{version}:" + ":".join(parts)


def invalidate_namespace(namespace: str) -> None:
    try:
        get_redis().incr(f"cache:{namespace}:ver")
    except redis.RedisError as exc:
        logger.warning("Invalidasi cache %s gagal: %s", namespace, exc)


# ---------------- Ambil dari cache atau muat dari DB ----------------

_LOCK_SECONDS = 10
_WAIT_STEPS, _WAIT_STEP_SECONDS = 10, 0.05


def cache_get_or_load(key: str, loader: Callable[[], Any], ttl: int) -> Any:
    cached = cache_get(key)
    if cached is not None:
        return cached

    client = get_redis()
    try:
        got_lock = bool(client.set(f"cache:lock:{key}", "1", nx=True, ex=_LOCK_SECONDS))
    except redis.RedisError:
        got_lock = True

    if got_lock:
        try:
            data = loader()
            cache_set(key, data, int(ttl * random.uniform(0.9, 1.1)))
            return data
        finally:
            cache_delete(f"cache:lock:{key}")

    for _ in range(_WAIT_STEPS):
        time.sleep(_WAIT_STEP_SECONDS)
        cached = cache_get(key)
        if cached is not None:
            return cached
    return loader()


RECO_CACHE_NAMESPACE = "reco2"


def reco_user_cache_key(user_id) -> str:
    return namespaced_key(RECO_CACHE_NAMESPACE, "user", str(user_id))


def reco_global_cache_key() -> str:
    return namespaced_key(RECO_CACHE_NAMESPACE, "global")


def invalidate_user_recommendations(user_id) -> None:
    cache_delete(reco_user_cache_key(user_id))


def user_cache_key(user_id) -> str:
    return f"cache:user:{user_id}"


def cache_user(user_id, data: dict) -> None:
    cache_set(user_cache_key(user_id), data, settings.USER_CACHE_TTL_SECONDS)
