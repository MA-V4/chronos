"""
Event model.

The events table is the source of truth for Chronos history. Every
state change in the system is recorded here as an immutable row before
the corresponding read-model table (jobs, workers) is updated. Replaying
events in order from an empty read model reproduces current state, and
replaying up to a cutoff timestamp reproduces a past state, which is
what the time-travel debugger is built on.

Events are never updated or deleted, only appended.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import EventType


class Event(Base):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    event_type: Mapped[EventType] = mapped_column(String(64), nullable=False)

    # the job or worker this event relates to, if any. not a foreign key:
    # events must remain valid independent of read-model row lifecycles
    # (e.g. job_created is what causes the jobs row to first exist).
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    worker_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    # type-specific data, e.g. {"retry_count": 1, "next_retry_at": "..."}
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Event id={self.id} type={self.event_type} job_id={self.job_id} worker_id={self.worker_id}>"
