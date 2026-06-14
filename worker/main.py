import asyncio
import subprocess
import sys
import uuid
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from sqlalchemy import select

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
from app.services.recovery import process_recovery, requeue_or_dead_letter, is_retry_due
from app.services.chaos import should_die, is_partitioned, consume_failure_injection
from app.services.projector import apply_to_job, apply_to_worker


POLL_INTERVAL_SECONDS = 2.0


async def register_worker(name: str) -> uuid.UUID:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Worker).where(Worker.name == name))
        worker = result.scalar_one_or_none()

        if worker is None:
            worker_id = uuid.uuid4()
            payload = {"worker_id": worker_id, "name": name}
            await append_event(session, EventType.WORKER_REGISTERED, worker_id=worker_id, payload=payload)
            worker = Worker(id=worker_id, name=name, status=WorkerStatus.ALIVE)
            session.add(worker)
        else:
            payload = {"worker_id": worker.id, "name": name}
            await append_event(session, EventType.WORKER_REGISTERED, worker_id=worker.id, payload=payload)
            apply_to_worker(worker, EventType.WORKER_REGISTERED, payload)

        await session.commit()
        return worker.id


async def heartbeat_loop(worker_id: uuid.UUID):
    redis = get_redis()
    while True:
        if not await is_partitioned(redis, worker_id):
            await send_heartbeat(redis, worker_id)
        await asyncio.sleep(settings.WORKER_HEARTBEAT_INTERVAL_SECONDS)


async def load_active_jobs(session) -> dict[uuid.UUID, JobNode]:
    """
    Pull every non-terminal job plus its dependency ids, build the
    in-memory graph the resolver needs. Jobs waiting on a retry
    backoff are excluded until next_retry_at has passed.
    """
    result = await session.execute(
        select(Job).where(
            Job.status.in_(
                [JobStatus.PENDING, JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.CLAIMED]
            )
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


async def run_job(session, redis, job: Job, worker_id) -> None:
    started_at = datetime.now(timezone.utc)
    started_payload = {"started_at": started_at}
    await append_event(session, EventType.JOB_STARTED, job_id=job.id, payload=started_payload)
    apply_to_job(job, EventType.JOB_STARTED, started_payload)
    await session.commit()
    await publish_job_event(redis, job.id, job.status, name=job.name, worker_id=str(worker_id))

    command = job.payload.get("command", "")

    if await consume_failure_injection(redis, job.id):
        command = "echo 'chaos: injected failure' >&2 && exit 1"

    try:
        proc = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=120
        )
        result = {"stdout": proc.stdout, "returncode": proc.returncode}

        if proc.returncode == 0:
            finished_at = datetime.now(timezone.utc)
            payload = {"finished_at": finished_at, "result": result}
            await append_event(session, EventType.JOB_SUCCEEDED, job_id=job.id, payload=payload)
            apply_to_job(job, EventType.JOB_SUCCEEDED, payload)
            await session.commit()
            await publish_job_event(redis, job.id, job.status, name=job.name, worker_id=str(worker_id))
            return
        else:
            error = proc.stderr
    except Exception as exc:
        result = None
        error = str(exc)

    finished_at = datetime.now(timezone.utc)
    payload = {"finished_at": finished_at, "error": error, "result": result}
    await append_event(session, EventType.JOB_FAILED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_FAILED, payload)
    await requeue_or_dead_letter(session, redis, job)


async def worker_loop(worker_id: uuid.UUID, name: str):
    redis = get_redis()

    while True:
        if await should_die(redis, worker_id):
            print(f"[{name}] received kill command, terminating")
            sys.exit(0)

        async with AsyncSessionLocal() as session:
            await process_recovery(session, redis)

            nodes = await load_active_jobs(session)
            candidate_ids = resolve_next(nodes)

            claimed_job = None
            for job_id in candidate_ids:
                if await try_claim_job(redis, job_id, worker_id):
                    result = await session.execute(select(Job).where(Job.id == job_id))
                    job = result.scalar_one()

                    payload = {"worker_id": worker_id}
                    await append_event(session, EventType.JOB_CLAIMED, job_id=job.id, payload=payload)
                    apply_to_job(job, EventType.JOB_CLAIMED, payload)

                    await session.commit()
                    await publish_job_event(redis, job.id, job.status, name=job.name, worker_id=str(worker_id))
                    claimed_job = job
                    break

            if claimed_job is None:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                continue

            await run_job(session, redis, claimed_job, worker_id)
            await release_job(redis, claimed_job.id, worker_id)


async def main():
    name = sys.argv[1] if len(sys.argv) > 1 else f"worker-{uuid.uuid4().hex[:8]}"
    worker_id = await register_worker(name)
    print(f"[{name}] registered as {worker_id}")

    await asyncio.gather(
        heartbeat_loop(worker_id),
        worker_loop(worker_id, name),
    )


if __name__ == "__main__":
    asyncio.run(main())
