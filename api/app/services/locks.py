import uuid

from redis.asyncio import Redis

from app.core.config import settings


LOCK_KEY_PREFIX = "job_lock"


def _lock_key(job_id: uuid.UUID) -> str:
    return f"{LOCK_KEY_PREFIX}:{job_id}"


async def try_claim_job(redis: Redis, job_id: uuid.UUID, worker_id: uuid.UUID) -> bool:
    """
    Attempt to claim a job. Returns True if this worker now owns it,
    False if another worker already holds the lock.

    The lock value is the worker's id, so we can later check who owns
    a lock (useful for releasing only your own locks, and for orphan
    detection in Act II).
    """
    key = _lock_key(job_id)
    acquired = await redis.set(
        key,
        str(worker_id),
        nx=True,
        ex=settings.JOB_CLAIM_LOCK_TTL_SECONDS,
    )
    return bool(acquired)


async def release_job(redis: Redis, job_id: uuid.UUID, worker_id: uuid.UUID) -> bool:
    """
    Release a job's lock, but only if this worker is the one holding it.

    Uses a small Lua script so the check-and-delete is atomic — without
    this, a worker could release a lock that's since been reassigned to
    someone else (e.g. after this worker's lock expired and was reclaimed).
    """
    key = _lock_key(job_id)
    script = """
    if redis.call("get", KEYS[1]) == ARGV[1] then
        return redis.call("del", KEYS[1])
    else
        return 0
    end
    """
    result = await redis.eval(script, 1, key, str(worker_id))
    return bool(result)


async def refresh_claim(redis: Redis, job_id: uuid.UUID, worker_id: uuid.UUID) -> bool:
    """
    Extend the TTL on a held lock, only if still owned by this worker.

    Used while a job is actively RUNNING, so a long-running job doesn't
    have its lock expire out from under it.
    """
    key = _lock_key(job_id)
    script = """
    if redis.call("get", KEYS[1]) == ARGV[1] then
        return redis.call("expire", KEYS[1], ARGV[2])
    else
        return 0
    end
    """
    result = await redis.eval(
        script, 1, key, str(worker_id), str(settings.JOB_CLAIM_LOCK_TTL_SECONDS)
    )
    return bool(result)