"""
Redis client setup.

Provides a synchronous Redis client for caching live queue state.
Redis is a read-optimization layer here — Postgres remains the source of truth.
"""

import redis

from app.core.config import settings

redis_client = redis.from_url(
    settings.REDIS_URL,
    decode_responses=True,
)


def get_redis() -> redis.Redis:
    """FastAPI dependency that returns the Redis client.

    Unlike DB sessions, the Redis client is a long-lived connection pool,
    so we return the same instance rather than yielding a new one.
    """
    return redis_client
