"""
Replay: rebuild job/worker read-model state purely from the events table.

This is the proof that Chronos's event log is the source of truth: if
replay_events() produces the same jobs/workers as live mutation did,
the projector and the live write paths are provably consistent. It is
also the mechanism behind the time-travel debugger - pass `up_to` to
reconstruct the system's state as of any past moment.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import Event
from app.services.projector import apply_job_event, apply_worker_event


_UUID_KEYS = {"job_id", "worker_id"}
_DATETIME_KEYS = {"started_at", "finished_at", "next_retry_at", "died_at"}


def _deserialize_payload(payload: dict) -> dict:
    """
    Convert payload values back to native UUID/datetime types where
    the projector expects them, undoing the stringification applied
    by append_event before storage in JSONB.
    """
    result = {}
    for key, value in payload.items():
        if value is None:
            result[key] = None
        elif key in _UUID_KEYS and isinstance(value, str):
            result[key] = uuid.UUID(value)
        elif key in _DATETIME_KEYS and isinstance(value, str):
            result[key] = datetime.fromisoformat(value)
        else:
            result[key] = value
    return result


async def replay_events(
    session: AsyncSession, up_to: datetime | None = None
) -> tuple[dict[uuid.UUID, dict], dict[uuid.UUID, dict]]:
    """
    Fold every event up to (and including) `up_to` into job and worker
    state dicts.

    Returns (jobs_by_id, workers_by_id), where each value is a dict of
    column name -> value, exactly as apply_job_event/apply_worker_event
    produce. If `up_to` is None, replays the entire log (current state).
    """
    query = select(Event).order_by(Event.created_at, Event.id)
    if up_to is not None:
        query = query.where(Event.created_at <= up_to)

    result = await session.execute(query)
    events = result.scalars().all()

    jobs: dict[uuid.UUID, dict] = {}
    workers: dict[uuid.UUID, dict] = {}

    for event in events:
        payload = _deserialize_payload(event.payload)

        if event.job_id is not None:
            current = jobs.get(event.job_id)
            jobs[event.job_id] = apply_job_event(current, event.event_type, payload)

        elif event.worker_id is not None:
            current = workers.get(event.worker_id)
            workers[event.worker_id] = apply_worker_event(current, event.event_type, payload)

        # events with neither job_id nor worker_id affect no entity state

    return jobs, workers
