"""
The projector: pure functions that compute job/worker read-model state
from events.

apply_job_event and apply_worker_event each take the current row state
(or None if it doesn't exist yet) plus an event, and return the new
state as a dict of fields to set. They never touch the database
directly, so they can be used both for live updates (apply to an
existing ORM row) and for replay from scratch (fold over all events
starting from None).

apply_to_job and apply_to_worker are the live-update helpers: they
read an ORM row into a dict, run it through the projector, and write
the result back onto the row, so the live write path and replay share
the exact same transition logic.

Chaos events are intentionally absent from apply_job_event and
apply_worker_event: they are recorded in the events table for the
time-travel timeline but do not change job or worker state by
themselves (the resulting job_failed/job_orphaned event is what does).
"""

from app.models.enums import EventType, JobStatus, WorkerStatus


def apply_job_event(current: dict | None, event_type: EventType, payload: dict) -> dict | None:
    """
    Compute the new job row state after applying one event.

    `current` is the existing row as a dict (or None if the job does
    not exist yet). Returns the new row as a dict, or the unchanged
    `current` if this event type does not affect job state.
    """
    if event_type == EventType.JOB_CREATED:
        return {
            "id": payload["job_id"],
            "name": payload["name"],
            "job_type": payload["job_type"],
            "payload": payload["payload"],
            "priority": payload["priority"],
            "status": JobStatus.PENDING,
            "idempotency_key": payload["idempotency_key"],
            "max_retries": payload["max_retries"],
            "retry_count": 0,
            "next_retry_at": None,
            "claimed_by": None,
            "result": None,
            "error": None,
            "started_at": None,
            "finished_at": None,
        }

    if current is None:
        raise ValueError(f"cannot apply {event_type} to job with no prior state")

    updated = dict(current)

    if event_type == EventType.JOB_CLAIMED:
        updated["status"] = JobStatus.CLAIMED
        updated["claimed_by"] = payload["worker_id"]

    elif event_type == EventType.JOB_STARTED:
        updated["status"] = JobStatus.RUNNING
        updated["started_at"] = payload["started_at"]

    elif event_type == EventType.JOB_SUCCEEDED:
        updated["status"] = JobStatus.SUCCEEDED
        updated["finished_at"] = payload["finished_at"]
        updated["result"] = payload.get("result")
        updated["error"] = None

    elif event_type == EventType.JOB_FAILED:
        updated["status"] = JobStatus.FAILED
        updated["finished_at"] = payload["finished_at"]
        updated["error"] = payload.get("error")
        updated["result"] = payload.get("result")

    elif event_type == EventType.JOB_ORPHANED:
        updated["status"] = JobStatus.ORPHANED
        updated["claimed_by"] = None

    elif event_type == EventType.JOB_RETRIED:
        updated["status"] = JobStatus.PENDING
        updated["claimed_by"] = None
        updated["retry_count"] = payload["retry_count"]
        updated["next_retry_at"] = payload["next_retry_at"]

    elif event_type == EventType.JOB_DEAD_LETTERED:
        updated["status"] = JobStatus.DEAD_LETTER
        updated["claimed_by"] = None
        updated["retry_count"] = payload["retry_count"]
        updated["next_retry_at"] = None

    elif event_type == EventType.JOB_CANCELLED:
        updated["status"] = JobStatus.CANCELLED

    else:
        return current

    return updated


def apply_worker_event(current: dict | None, event_type: EventType, payload: dict) -> dict | None:
    """
    Compute the new worker row state after applying one event.

    Same shape as apply_job_event: current is the existing row as a
    dict or None, returns the new row as a dict.
    """
    if event_type == EventType.WORKER_REGISTERED:
        if current is None:
            return {
                "id": payload["worker_id"],
                "name": payload["name"],
                "status": WorkerStatus.ALIVE,
                "last_heartbeat_at": None,
                "died_at": None,
            }
        updated = dict(current)
        updated["status"] = WorkerStatus.ALIVE
        updated["died_at"] = None
        return updated

    if current is None:
        raise ValueError(f"cannot apply {event_type} to worker with no prior state")

    updated = dict(current)

    if event_type == EventType.WORKER_HEARTBEAT_LOST:
        updated["status"] = WorkerStatus.DEAD
        updated["died_at"] = payload["died_at"]

    else:
        return current

    return updated


def apply_to_job(job, event_type, payload) -> None:
    """
    Mutate an existing Job ORM row in place using the projector.

    Converts the row to a dict, runs it through apply_job_event, and
    writes the resulting fields back onto the row. Used by the live
    write path so every mutation goes through the same logic replay uses.

    created_at and updated_at are excluded: they are managed by the
    database (server_default / onupdate) and reading them here after a
    commit can trigger an async attribute refresh from sync code.
    """
    skip = {"id", "created_at", "updated_at"}
    current = {c.name: getattr(job, c.name) for c in job.__table__.columns if c.name not in skip}
    updated = apply_job_event(current, event_type, payload)
    for key, value in updated.items():
        if key not in skip:
            setattr(job, key, value)


def apply_to_worker(worker, event_type, payload) -> None:
    """
    Mutate an existing Worker ORM row in place using the projector.

    registered_at is excluded for the same reason created_at/updated_at
    are excluded in apply_to_job: it is server-managed and reading it
    after a commit can trigger an async attribute refresh from sync code.
    """
    skip = {"id", "registered_at"}
    current = {c.name: getattr(worker, c.name) for c in worker.__table__.columns if c.name not in skip}
    updated = apply_worker_event(current, event_type, payload)
    for key, value in updated.items():
        if key not in skip:
            setattr(worker, key, value)