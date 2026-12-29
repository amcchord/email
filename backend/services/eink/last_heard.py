"""When Home Assistant last answered, kept in Redis so every API worker agrees.

Only for the front page's "Last heard from at 7:52". Neither function ever raises: a page
must render when Redis is down, and then it simply doesn't say.
"""
from __future__ import annotations

import logging
from typing import Optional

import redis.asyncio as aioredis

from backend.config import get_settings

logger = logging.getLogger(__name__)

_KEEP_SECONDS = 14 * 24 * 3600
_TIMEOUT = 1.0


def _key(user_id: int) -> str:
    return f"eink:last-heard:{user_id}"


def _client() -> aioredis.Redis:
    return aioredis.from_url(get_settings().redis_url, decode_responses=True,
                             socket_connect_timeout=_TIMEOUT, socket_timeout=_TIMEOUT)


async def remember(user_id: int, when: str) -> None:
    try:
        async with _client() as client:
            await client.set(_key(user_id), when, ex=_KEEP_SECONDS)
    except Exception as e:
        logger.warning("Couldn't note when Home Assistant last answered: %s", e)


async def recall(user_id: int) -> Optional[str]:
    try:
        async with _client() as client:
            return await client.get(_key(user_id))
    except Exception as e:
        logger.warning("Couldn't read when Home Assistant last answered: %s", e)
        return None
