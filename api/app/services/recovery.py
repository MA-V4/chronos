"""
Recovery logic for Act II: detecting dead workers, reclaiming their
orphaned jobs, and applying retry/backoff policy to failed jobs.

Called once per poll cycle by every worker, before resolving the next
job to claim. Any live worker can perform recovery, so the system has
no single point of failure for this responsibility.

Every state change here is recorded as an event before the projector
updates the corresponding row, keeping the events table and read models
in sync.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from app.core.config import settings
from app.models.job import Job
from app.models.worker import Worker
from app.models.enums import JobStatus, WorkerStatus, WORKER_OWNED_JOB_STATUSES, EventType
from app.services.heartbeat import is_worker_alive
from app.services.events import publish_job_event, append_event
from app.services.projector import apply_to_job, apply_to_worker


async def reclaim_orphaned_jobs(session: AsyncSession, redis: Redis) -> list[Job]:
    """
    Find jobs owned by workers whose heartbeat has expired, mark the
    worker as dead, and return those jobs to the queue.

    A job counts as orphaned if it is CLAIMED or RUNNING and its owning
    worker has no live heartbeat in Redis. Reclaimed jobs go through the
    same retry/backoff path as a normal failure, since we cannot know
    whether the dead worker's side effects completed.
    """
    result = await session.execute(
        select(Job).where(Job.status.in_(WORKER_OWNED_JOB_STATUSES)).where(Job.claimed_by.isnot(None))
    )
    owned_jobs = result.scalars().all()

    if not owned_jobs:
        return []

    worker_ids = {job.claimed_by for job in owned_jobs}
    dead_worker_ids = set()
    for worker_id in worker_ids:
        if not await is_worker_alive(redis, worker_id):
            dead_worker_ids.add(worker_id)

    if not dead_worker_ids:
        return []

    result = await session.execute(select(Worker).where(Worker.id.in_(dead_worker_ids)))
    for worker in result.scalars().all():
        if worker.status != WorkerStatus.DEAD:
            died_at = datetime.now(timezone.utc)
            await append_event(
                session, EventType.WORKER_HEARTBEAT_LOST,
                worker_id=worker.id, payload={"died_at": died_at},
            )
            apply_to_worker(worker, EventType.WORKER_HEARTBEAT_LOST, {"died_at": died_at})

    reclaimed = []
    for job in owned_jobs:
        if job.claimed_by in dead_worker_ids:
            await append_event(session, EventType.JOB_ORPHANED, job_id=job.id, payload={})
            apply_to_job(job, EventType.JOB_ORPHANED, {})
            reclaimed.append(job)

    await session.commit()
    return reclaimed


def compute_backoff_seconds(retry_count: int) -> float:
    """
    Exponential backoff: base * 2^retry_count.

    retry_count is the number of attempts already made, so the first
    retry (retry_count=1) waits base*2, the second waits base*4, etc.
    """
    return settings.DEFAULT_RETRY_BACKOFF_BASE_SECONDS * (2 ** retry_count)


async def requeue_or_dead_letter(session: AsyncSession, redis: Redis, job: Job) -> None:
    """
    Apply retry policy to a job that just failed or was orphaned.

    If retries remain, increment retry_count, set next_retry_at using
    exponential backoff, and reset status to PENDING so the resolver
    can pick it up again once the backoff elapses. If retries are
    exhausted, move the job to DEAD_LETTER.

    This is the single place retry/backoff/dead-letter decisions are
    made, so FAILED and ORPHANED jobs are handled identically.
    """
    next_retry_count = job.retry_count + 1

    if next_retry_count > job.max_retries:
        payload = {"retry_count": next_retry_count}
        await append_event(session, EventType.JOB_DEAD_LETTERED, job_id=job.id, payload=payload)
        apply_to_job(job, EventType.JOB_DEAD_LETTERED, payload)
        await session.commit()
        await publish_job_event(
            redis, job.id, job.status, name=job.name, retry_count=job.retry_count
        )
        return

    backoff = compute_backoff_seconds(next_retry_count)
    next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff)

    payload = {"retry_count": next_retry_count, "next_retry_at": next_retry_at}
    await append_event(session, EventType.JOB_RETRIED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_RETRIED, payload)

    await session.commit()
    await publish_job_event(
        redis,
        job.id,
        job.status,
        name=job.name,
        retry_count=job.retry_count,
        next_retry_at=job.next_retry_at.isoformat(),
    )


async def process_recovery(session: AsyncSession, redis: Redis) -> None:
    """
    Full recovery pass for one poll cycle: reclaim orphans, then run
    each through the retry/dead-letter decision.

    Called by every worker before it tries to claim new work.
    """
    orphaned = await reclaim_orphaned_jobs(session, redis)
    for job in orphaned:
        await publish_job_event(redis, job.id, job.status, name=job.name)
        await requeue_or_dead_letter(session, redis, job)


async def is_retry_due(job: Job) -> bool:
    """
    A PENDING job with next_retry_at set is only eligible once that
    time has passed. Jobs without next_retry_at (first attempt) are
    always eligible.
    """
    if job.next_retry_at is None:
        return True
    return datetime.now(timezone.utc) >= job.next_retry_at
