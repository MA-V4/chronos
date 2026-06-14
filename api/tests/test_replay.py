"""
Replay equivalence tests.

These run a realistic sequence of event-sourced mutations directly
against the database (the same operations the worker performs), then
verify that replay_events() reproduces the exact same job/worker state
purely from the events table. This is the core correctness proof for
Act II's event sourcing refactor.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base
from app.models.job import Job
from app.models.worker import Worker
from app.models.enums import EventType, JobStatus, WorkerStatus
from app.services.events import append_event
from app.services.projector import apply_job_event, apply_to_job, apply_to_worker
from app.services.replay import replay_events


@pytest_asyncio.fixture
async def session():
    """
    A real database session against the same Postgres instance used by
    the app, wrapped so each test starts from a clean events/jobs/workers
    table and rolls back afterward.
    """
    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)

    async with SessionLocal() as sess:
        # ensure a clean slate for this test
        from sqlalchemy import text
        await sess.execute(text("DELETE FROM job_dependencies"))
        await sess.execute(text("DELETE FROM jobs"))
        await sess.execute(text("DELETE FROM workers"))
        await sess.execute(text("DELETE FROM events"))
        await sess.commit()

        yield sess

        await sess.execute(text("DELETE FROM job_dependencies"))
        await sess.execute(text("DELETE FROM jobs"))
        await sess.execute(text("DELETE FROM workers"))
        await sess.execute(text("DELETE FROM events"))
        await sess.commit()

    await engine.dispose()


def _row_to_dict(row, skip: set[str]) -> dict:
    return {c.name: getattr(row, c.name) for c in row.__table__.columns if c.name not in skip}


async def _create_job(session, name, idempotency_key, max_retries=2) -> Job:
    job_id = uuid.uuid4()
    payload = {
        "job_id": job_id,
        "name": name,
        "job_type": "shell",
        "payload": {"command": "echo hi"},
        "priority": 1,
        "idempotency_key": idempotency_key,
        "max_retries": max_retries,
    }
    await append_event(session, EventType.JOB_CREATED, job_id=job_id, payload=payload)
    initial = apply_job_event(None, EventType.JOB_CREATED, payload)
    job = Job(**initial)
    session.add(job)
    await session.flush()
    await session.commit()
    return job


async def _register_worker(session, name) -> Worker:
    worker_id = uuid.uuid4()
    payload = {"worker_id": worker_id, "name": name}
    await append_event(session, EventType.WORKER_REGISTERED, worker_id=worker_id, payload=payload)
    worker = Worker(id=worker_id, name=name, status=WorkerStatus.ALIVE)
    session.add(worker)
    await session.commit()
    return worker


@pytest.mark.asyncio
async def test_replay_matches_clean_success(session):
    worker = await _register_worker(session, "worker-replay-1")
    job = await _create_job(session, "task-success", "replay-success")

    payload = {"worker_id": worker.id}
    await append_event(session, EventType.JOB_CLAIMED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_CLAIMED, payload)
    await session.commit()

    started_at = datetime.now(timezone.utc)
    payload = {"started_at": started_at}
    await append_event(session, EventType.JOB_STARTED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_STARTED, payload)
    await session.commit()

    finished_at = datetime.now(timezone.utc)
    payload = {"finished_at": finished_at, "result": {"returncode": 0}}
    await append_event(session, EventType.JOB_SUCCEEDED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_SUCCEEDED, payload)
    await session.commit()

    jobs_replayed, workers_replayed = await replay_events(session)

    live_state = _row_to_dict(job, skip={"created_at", "updated_at"})
    replayed_state = jobs_replayed[job.id]

    assert replayed_state == live_state
    assert replayed_state["status"] == JobStatus.SUCCEEDED


@pytest.mark.asyncio
async def test_replay_matches_fail_retry_succeed(session):
    worker_a = await _register_worker(session, "worker-replay-a")
    worker_b = await _register_worker(session, "worker-replay-b")
    job = await _create_job(session, "task-flaky", "replay-flaky", max_retries=2)

    # first attempt: claim, start, fail
    payload = {"worker_id": worker_a.id}
    await append_event(session, EventType.JOB_CLAIMED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_CLAIMED, payload)
    await session.commit()

    started_at_1 = datetime.now(timezone.utc)
    payload = {"started_at": started_at_1}
    await append_event(session, EventType.JOB_STARTED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_STARTED, payload)
    await session.commit()

    finished_at_1 = datetime.now(timezone.utc)
    payload = {"finished_at": finished_at_1, "error": "boom", "result": {"returncode": 1}}
    await append_event(session, EventType.JOB_FAILED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_FAILED, payload)
    await session.commit()

    # retried with backoff
    next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=4)
    payload = {"retry_count": 1, "next_retry_at": next_retry_at}
    await append_event(session, EventType.JOB_RETRIED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_RETRIED, payload)
    await session.commit()

    # second attempt: different worker, succeeds
    payload = {"worker_id": worker_b.id}
    await append_event(session, EventType.JOB_CLAIMED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_CLAIMED, payload)
    await session.commit()

    started_at_2 = datetime.now(timezone.utc)
    payload = {"started_at": started_at_2}
    await append_event(session, EventType.JOB_STARTED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_STARTED, payload)
    await session.commit()

    finished_at_2 = datetime.now(timezone.utc)
    payload = {"finished_at": finished_at_2, "result": {"returncode": 0}}
    await append_event(session, EventType.JOB_SUCCEEDED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_SUCCEEDED, payload)
    await session.commit()

    jobs_replayed, workers_replayed = await replay_events(session)

    live_state = _row_to_dict(job, skip={"created_at", "updated_at"})
    replayed_state = jobs_replayed[job.id]

    assert replayed_state == live_state
    assert replayed_state["status"] == JobStatus.SUCCEEDED
    assert replayed_state["retry_count"] == 1
    assert replayed_state["claimed_by"] == worker_b.id
    assert replayed_state["error"] is None


@pytest.mark.asyncio
async def test_time_travel_to_intermediate_state(session):
    worker = await _register_worker(session, "worker-replay-tt")
    job = await _create_job(session, "task-tt", "replay-tt", max_retries=2)

    payload = {"worker_id": worker.id}
    await append_event(session, EventType.JOB_CLAIMED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_CLAIMED, payload)
    await session.commit()

    started_at = datetime.now(timezone.utc)
    payload = {"started_at": started_at}
    await append_event(session, EventType.JOB_STARTED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_STARTED, payload)
    await session.commit()

    finished_at = datetime.now(timezone.utc)
    payload = {"finished_at": finished_at, "error": "boom", "result": {"returncode": 1}}
    await append_event(session, EventType.JOB_FAILED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_FAILED, payload)
    await session.commit()

    # snapshot the actual created_at of the JOB_FAILED event (the
    # database's own timestamp, not Python's clock) as the cutoff
    from app.models.event import Event
    result = await session.execute(
        select(Event).where(Event.job_id == job.id).order_by(Event.created_at.desc(), Event.id.desc())
    )
    cutoff = result.scalars().first().created_at

    # ensure the retry event gets a strictly later created_at
    import asyncio
    await asyncio.sleep(0.01)

    next_retry_at = cutoff + timedelta(seconds=4)
    payload = {"retry_count": 1, "next_retry_at": next_retry_at}
    await append_event(session, EventType.JOB_RETRIED, job_id=job.id, payload=payload)
    apply_to_job(job, EventType.JOB_RETRIED, payload)
    await session.commit()

    # replay up to the cutoff should show FAILED, not the later PENDING/retried state
    jobs_at_cutoff, _ = await replay_events(session, up_to=cutoff)
    assert jobs_at_cutoff[job.id]["status"] == JobStatus.FAILED
    assert jobs_at_cutoff[job.id]["retry_count"] == 0

    # full replay shows the retried state
    jobs_now, _ = await replay_events(session)
    assert jobs_now[job.id]["status"] == JobStatus.PENDING
    assert jobs_now[job.id]["retry_count"] == 1

@pytest.mark.asyncio
async def test_replay_matches_worker_lifecycle(session):
    worker = await _register_worker(session, "worker-replay-lifecycle")

    died_at = datetime.now(timezone.utc)
    payload = {"died_at": died_at}
    await append_event(session, EventType.WORKER_HEARTBEAT_LOST, worker_id=worker.id, payload=payload)
    apply_to_worker(worker, EventType.WORKER_HEARTBEAT_LOST, payload)
    await session.commit()

    _, workers_replayed = await replay_events(session)

    live_state = _row_to_dict(worker, skip={"registered_at"})
    replayed_state = workers_replayed[worker.id]

    assert replayed_state == live_state
    assert replayed_state["status"] == WorkerStatus.DEAD
