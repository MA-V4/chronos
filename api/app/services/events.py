"""
Events service: two distinct responsibilities that share a name on
purpose, since they are two views of the same thing.

append_event writes a row to the events table, the durable, replayable
history that the projector and time-travel debugger read from.

publish_job_event sends a lightweight notification over Redis pub/sub,
so the WebSocket can push live updates to connected clients. This is
fire-and-forget and not replayable; it exists purely for real-time UX.
"""

import json
import uuid

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import Event
from app.models.enums import EventType

EVENTS_CHANNEL = "chronos:job_events"


def _json_safe(value):
    """
    Recursively convert UUID and datetime values to strings so a
    payload dict can be stored in a JSONB column.

    Event payloads naturally contain UUIDs (job_id, worker_id) and
    datetimes (started_at, next_retry_at), neither of which the default
    JSON encoder handles. Converting them here keeps every call site
    free to build payloads with native Python types.
    """
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


async def append_event(
    session: AsyncSession,
    event_type: EventType,
    job_id: uuid.UUID | None = None,
    worker_id: uuid.UUID | None = None,
    payload: dict | None = None,
) -> Event:
    """
    Append an immutable event to the events table.

    This is the single write path into Chronos's history. Callers
    append the event in the same transaction as the read-model
    mutation it corresponds to, so the two never diverge.
    """
    event = Event(
        event_type=event_type,
        job_id=job_id,
        worker_id=worker_id,
        payload=_json_safe(payload or {}),
    )
    session.add(event)
    await session.flush()
    return event


async def publish_job_event(redis: Redis, job_id: uuid.UUID, status: str, **extra) -> None:
    """
    Publish a job status change to the events channel.

    Workers call this after updating a job's status, so anything
    subscribed (the WebSocket endpoint) finds out immediately.
    """
    message = {"job_id": str(job_id), "status": status, **extra}
    await redis.publish(EVENTS_CHANNEL, json.dumps(message))
