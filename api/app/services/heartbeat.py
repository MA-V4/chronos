import uuid

from redis.asyncio import Redis

from app.core.config import settings


HEARTBEAT_KEY_PREFIX = "worker_heartbeat"


def _heartbeat_key(worker_id: uuid.UUID) -> str:
    return f"{HEARTBEAT_KEY_PREFIX}:{worker_id}"


async def send_heartbeat(redis: Redis, worker_id: uuid.UUID) -> None:
    """
    Write a heartbeat for this worker, with a TTL slightly longer than
    the heartbeat interval. If the worker stops calling this, the key
    expires on its own and the worker is considered dead.
    """
    key = _heartbeat_key(worker_id)
    await redis.set(key, "alive", ex=int(settings.WORKER_HEARTBEAT_TIMEOUT_SECONDS))


async def is_worker_alive(redis: Redis, worker_id: uuid.UUID) -> bool:
    """
    Check whether a worker's heartbeat key still exists.

    A missing key means either the worker never started, or its last
    heartbeat expired - both cases we treat as "dead" from Chronos's
    point of view.
    """
    key = _heartbeat_key(worker_id)
    return bool(await redis.exists(key))


async def list_alive_worker_ids(redis: Redis) -> set[uuid.UUID]:
    """
    Return the IDs of all workers with a current heartbeat.

    Used by the reconciliation logic (Act II) to find workers in
    Postgres marked ALIVE that no longer have a heartbeat - i.e.
    workers that died without a clean shutdown.
    """
    keys = await redis.keys(f"{HEARTBEAT_KEY_PREFIX}:*")
    ids = set()
    for key in keys:
        raw_id = key.split(":", 1)[1]
        ids.add(uuid.UUID(raw_id))
    return ids