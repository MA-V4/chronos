"""
Chaos injection primitives for Act II demos.

Commands are written to Redis as simple keys that workers check on
each poll cycle (kill, partition) or before executing a specific job
(inject_failure). This keeps the API and worker processes decoupled,
consistent with how locking and heartbeats already work.
"""

import uuid

from redis.asyncio import Redis


KILL_KEY_PREFIX = "chaos:kill_worker"
PARTITION_KEY_PREFIX = "chaos:partition_worker"
INJECT_FAILURE_KEY_PREFIX = "chaos:fail_job"


def _kill_key(worker_id: uuid.UUID) -> str:
    return f"{KILL_KEY_PREFIX}:{worker_id}"


def _partition_key(worker_id: uuid.UUID) -> str:
    return f"{PARTITION_KEY_PREFIX}:{worker_id}"


def _inject_failure_key(job_id: uuid.UUID) -> str:
    return f"{INJECT_FAILURE_KEY_PREFIX}:{job_id}"


async def command_kill_worker(redis: Redis, worker_id: uuid.UUID) -> None:
    """Mark a worker for self-termination on its next poll cycle."""
    await redis.set(_kill_key(worker_id), "1", ex=300)


async def should_die(redis: Redis, worker_id: uuid.UUID) -> bool:
    """Check whether this worker has been told to kill itself."""
    return bool(await redis.exists(_kill_key(worker_id)))


async def command_partition_worker(redis: Redis, worker_id: uuid.UUID, duration_seconds: int) -> None:
    """
    Mark a worker as partitioned: it should stop sending heartbeats
    for the given duration while continuing to run its current job.
    """
    await redis.set(_partition_key(worker_id), "1", ex=duration_seconds)


async def is_partitioned(redis: Redis, worker_id: uuid.UUID) -> bool:
    """Check whether this worker should currently withhold heartbeats."""
    return bool(await redis.exists(_partition_key(worker_id)))


async def command_inject_failure(redis: Redis, job_id: uuid.UUID) -> None:
    """
    Mark a job to forcibly fail on its next execution attempt,
    regardless of its actual payload. One-shot: cleared after use.
    """
    await redis.set(_inject_failure_key(job_id), "1", ex=300)


async def consume_failure_injection(redis: Redis, job_id: uuid.UUID) -> bool:
    """
    Check and clear the failure injection flag for a job.

    Returns True if this execution should be forced to fail. Using
    GETDEL makes the check-and-clear atomic, so the flag applies to
    exactly one execution attempt.
    """
    key = _inject_failure_key(job_id)
    result = await redis.getdel(key)
    return result is not None
