"""
Reset the database to a clean state for demo/showcase purposes.
Clears all jobs, workers, events, and Redis state.

Usage:
  cd api
  python scripts/reset_demo.py
"""

import asyncio
from sqlalchemy import text
from app.core.database import AsyncSessionLocal
from app.core.redis_client import get_redis


async def reset():
    print("Clearing database...")
    async with AsyncSessionLocal() as session:
        await session.execute(text("DELETE FROM job_dependencies"))
        await session.execute(text("DELETE FROM events"))
        await session.execute(text("DELETE FROM jobs"))
        await session.execute(text("DELETE FROM workers"))
        await session.commit()
    print("Clearing Redis...")
    redis = get_redis()
    await redis.flushall()
    print("Done — database and Redis are clean.")


if __name__ == "__main__":
    asyncio.run(reset())