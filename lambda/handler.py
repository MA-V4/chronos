"""
Chronos Lambda Worker — burst execution mode.

Unlike the persistent worker (worker/main.py) which runs a continuous
poll loop, this handler claims and executes exactly one job per
invocation. It is designed to be triggered by:

  - AWS EventBridge (scheduled, e.g. every 30s for steady-state burst)
  - API Gateway POST /workers/invoke (on-demand burst when queue depth spikes)
  - SQS trigger (future: job submissions directly enqueue Lambda invocations)

The handler shares all backend services with the persistent worker —
the same DAG resolver, Redis locks, projector, and event sourcing
pipeline. A Lambda worker and a persistent worker can run concurrently
against the same Postgres/Redis without conflict, since job claiming
is race-condition-safe via Redis SET NX EX.

Environment variables required:
  DATABASE_URL      — asyncpg connection string to RDS Postgres
  REDIS_URL         — Redis connection string to ElastiCache
  WORKER_NAME       — logical name for this Lambda function's worker identity
                      (defaults to the Lambda function name via AWS_LAMBDA_FUNCTION_NAME)
"""

import asyncio
import json
import os
import subprocess
import uuid
from datetime import datetime, timezone

# Lambda execution environment has the api/ directory on PYTHONPATH
# (configured in template.yaml via PythonPath or Lambda layer)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.redis_client import get_redis
from app.models.job import Job
from app.models.worker import Worker
from app.models.enums import JobStatus, WorkerStatus, EventType
from app.services.dag import JobNode, resolve_next
from app.services.locks import try_claim_job, release_job
from app.services.heartbeat import send_heartbeat
from app.services.events import publish_job_event, append_event
from app.services.recovery import process_recovery, is_retry_due
from app.services.projector import apply_to_job, apply_to_worker
from app.services.chaos import consume_failure_injection


WORKER_NAME = (
    os.environ.get("WORKER_NAME")
    or os.environ.get("AWS_LAMBDA_FUNCTION_NAME")
    or f"lambda-worker-{uuid.uuid4().hex[:8]}"
)


async def _register_worker(session: AsyncSession) -> uuid.UUID:
    """
    Register or revive this Lambda invocation as a worker.

    Each invocation uses the same logical worker name (WORKER_NAME)
    so the worker list stays clean — Lambda workers don't accumulate
    as hundreds of distinct rows, they all share one identity that
    appears alive while invocations are running and dead between them.
    """
    result = await session.execute(select(Worker).where(Worker.name == WORKER_NAME))
    worker = result.scalar_one_or_none()

    if worker is None:
        worker_id = uuid.uuid4()
        payload = {"worker_id": worker_id, "name": WORKER_NAME}
        await append_event(session, EventType.WORKER_REGISTERED, worker_id=worker_id, payload=payload)
        worker = Worker(id=worker_id, name=WORKER_NAME, status=WorkerStatus.ALIVE)
        session.add(worker)
    else:
        payload = {"worker_id": worker.id, "name": WORKER_NAME}
        await append_event(session, EventType.WORKER_REGISTERED, worker_id=worker.id, payload=payload)
        apply_to_worker(worker, EventType.WORKER_REGISTERED, payload)

    await session.commit()
    return worker.id


async def _load_eligible_jobs(session: AsyncSession) -> dict[uuid.UUID, JobNode]:
    result = await session.execute(
        select(Job).where(
            Job.status.in_([JobStatus.PENDING, JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.CLAIMED])
        )
    )
    jobs = result.scalars().unique().all()

    nodes = {}
    for job in jobs:
        if job.status == JobStatus.PENDING and not await is_retry_due(job):
            continue
        await session.refresh(job, attribute_names=["dependencies"])
        dep_ids = frozenset(dep.id for dep in job.dependencies)
        nodes[job.id] = JobNode(
            id=job.id,
            status=job.status,
            priority=job.priority,
            depends_on=dep_ids,
        )
    return nodes


async def _run_job(session: AsyncSession, redis, job: Job, worker_id: uuid.UUID) -> dict:
    """
    Execute one job and return a result summary.
    Mirrors the run_job logic in worker/main.py exactly.
    """
    started_at = datetime.now(timezone.utc)
    await append_event(session, EventType.JOB_STARTED, job_id=job.id, payload={"started_at": started_at})
    apply_to_job(job, EventType.JOB_STARTED, {"started_at": started_at})
    await session.commit()
    await publish_job_event(redis, job.id, job.status, name=job.name, worker_id=str(worker_id))

    command = job.payload.get("command", "")
    if await consume_failure_injection(redis, job.id):
        command = "echo 'chaos: injected failure' >&2 && exit 1"

    try:
        proc = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=120)
        result = {"stdout": proc.stdout, "returncode": proc.returncode}

        if proc.returncode == 0:
            finished_at = datetime.now(timezone.utc)
            payload = {"finished_at": finished_at, "result": result}
            await append_event(session, EventType.JOB_SUCCEEDED, job_id=job.id, payload=payload)
            apply_to_job(job, EventType.JOB_SUCCEEDED, payload)
            await session.commit()
            await publish_job_event(redis, job.id, job.status, name=job.name, worker_id=str(worker_id))
            return {"outcome": "succeeded", "job_id": str(job.id), "name": job.name}
        else:
            error = proc.stderr
    except Exception as exc:
        result = None
        error = str(exc)

    from app.services.recovery import requeue_or_dead_letter
    finished_at = datetime.now(timezone.utc)
    payload = {"finished_at": finished_at, "error": error, "result": result}
    await append_event(session, EventType.JOB_FAILED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_FAILED, payload)
    await requeue_or_dead_letter(session, redis, job)

    return {"outcome": "failed", "job_id": str(job.id), "name": job.name, "error": error}


async def _handler_async(event: dict, context) -> dict:
    redis = get_redis()

    async with AsyncSessionLocal() as session:
        # run recovery pass first — Lambda workers participate in
        # dead worker detection just like persistent workers
        await process_recovery(session, redis)

        worker_id = await _register_worker(session)
        await send_heartbeat(redis, worker_id)

    async with AsyncSessionLocal() as session:
        nodes = await _load_eligible_jobs(session)
        candidates = resolve_next(nodes)

        if not candidates:
            return {
                "statusCode": 200,
                "body": json.dumps({"outcome": "no_work", "worker": WORKER_NAME}),
            }

        for job_id in candidates:
            if await try_claim_job(redis, job_id, worker_id):
                result = await session.execute(select(Job).where(Job.id == job_id))
                job = result.scalar_one()

                claim_payload = {"worker_id": worker_id}
                await append_event(session, EventType.JOB_CLAIMED, job_id=job.id, payload=claim_payload)
                apply_to_job(job, EventType.JOB_CLAIMED, claim_payload)
                await session.commit()
                await publish_job_event(redis, job.id, job.status, name=job.name, worker_id=str(worker_id))

                outcome = await _run_job(session, redis, job, worker_id)
                await release_job(redis, job.id, worker_id)

                return {
                    "statusCode": 200,
                    "body": json.dumps(outcome),
                }

    return {
        "statusCode": 200,
        "body": json.dumps({"outcome": "no_work", "worker": WORKER_NAME}),
    }


def handler(event: dict, context) -> dict:
    """
    AWS Lambda entry point.

    Runs the async handler in a new event loop. Lambda's execution
    environment doesn't provide a running loop, so we create one
    per invocation — this is the standard pattern for async Lambda
    handlers without a framework like Mangum.
    """
    return asyncio.run(_handler_async(event, context))