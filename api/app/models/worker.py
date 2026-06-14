"""
Worker model.

A Worker row represents a worker process that has registered itself
with Chronos. Liveness itself is tracked primarily via Redis heartbeats
(fast, ephemeral), but Postgres holds the durable record of worker
identity and last-known status for querying/auditing and for the
mission-control UI's worker station list.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import WorkerStatus


class Worker(Base):
    __tablename__ = "workers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Human-friendly name, e.g. "worker-1" — shown on mission control.
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)

    status: Mapped[WorkerStatus] = mapped_column(
        String(16), nullable=False, default=WorkerStatus.ALIVE
    )

    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    died_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    jobs: Mapped[list["Job"]] = relationship("Job", back_populates="worker")

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Worker id={self.id} name={self.name!r} status={self.status}>"
