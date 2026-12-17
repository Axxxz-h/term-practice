"""Minimal worker health probe; task processing is added with the queue tasks."""

import asyncio

from redis.asyncio import Redis

from app.core.settings import Settings


async def check_health() -> bool:
    client = Redis.from_url(Settings().redis_url, socket_connect_timeout=2)
    try:
        return await client.ping()
    finally:
        await client.aclose()


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(check_health()) else 1)
