import logging

import redis

from app.core.config import settings
from app.core.errors import ServiceUnavailable

logger = logging.getLogger(__name__)

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
            health_check_interval=30,
        )
    return _client


def set_redis_client(client: redis.Redis | None) -> None:
    global _client
    _client = client


def redis_unavailable(exc: Exception) -> None:
    logger.error("Redis tidak tersedia: %s", exc)
    if not settings.REDIS_FAIL_OPEN:
        raise ServiceUnavailable("Layanan sementara tidak tersedia, coba lagi nanti")
