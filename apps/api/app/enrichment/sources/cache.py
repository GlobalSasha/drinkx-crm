"""Tiny async Redis cache for source results."""
from __future__ import annotations

import asyncio
import hashlib
import json
import weakref
from typing import Any

import redis.asyncio as redis_asyncio
import structlog

from app.config import get_settings

log = structlog.get_logger()

_CACHE_TTL_SECONDS = 24 * 60 * 60  # 24h, per ARCHITECTURE.md
_CACHE_PREFIX = "enrich"


# One client per event loop, not one per process. A Celery task runs in its
# own `asyncio.run(...)`; a client cached for the whole process keeps
# connections bound to the first task's loop, and every later task in the same
# worker child dies with "Event loop is closed" — which the fail-closed AI
# budget guard then reads as "no budget".
_CLIENTS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, redis_asyncio.Redis]" = (
    weakref.WeakKeyDictionary()
)


def get_redis() -> redis_asyncio.Redis:
    """Redis client of the running event loop. Reused across requests."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No loop yet (sync caller): nothing to key on, hand out a fresh one.
        return redis_asyncio.from_url(get_settings().redis_url, decode_responses=True)
    # The client's connections reference their loop, so a closed loop would
    # never be garbage-collected out of the weak dict on its own.
    for dead in [lp for lp in _CLIENTS if lp.is_closed()]:
        _CLIENTS.pop(dead, None)
    client = _CLIENTS.get(loop)
    if client is None:
        client = redis_asyncio.from_url(get_settings().redis_url, decode_responses=True)
        _CLIENTS[loop] = client
    return client


# Kept from the `lru_cache` days so callers and tests can still reset it.
get_redis.cache_clear = _CLIENTS.clear  # type: ignore[attr-defined]


def _cache_key(source: str, query: str) -> str:
    h = hashlib.sha1(query.encode("utf-8")).hexdigest()[:16]
    return f"{_CACHE_PREFIX}:{source}:{h}"


async def cache_get(source: str, query: str) -> dict[str, Any] | None:
    try:
        client = get_redis()
        raw = await client.get(_cache_key(source, query))
        if raw is None:
            return None
        return json.loads(raw)
    except Exception as e:
        # Cache miss > cache outage; never let cache failures break the request
        log.warning("cache.get_failed", source=source, error=str(e))
        return None


async def cache_set(source: str, query: str, value: dict[str, Any]) -> None:
    try:
        client = get_redis()
        await client.setex(
            _cache_key(source, query),
            _CACHE_TTL_SECONDS,
            json.dumps(value, ensure_ascii=False),
        )
    except Exception as e:
        log.warning("cache.set_failed", source=source, error=str(e))
