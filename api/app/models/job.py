"""
Job model.

A Job is a single unit of work in Chronos. Jobs form a DAG via the
`job_dependencies` association table: a job becomes QUEUED only once
every job it depends on has reached SUCCEEDED.

Design notes:
- `priority`: higher value = scheduled first among otherwise-eligible jobs.
- `payload`: opaque JSON blob interpreted by the worker's executor for
  this job's `job_type` (e.g. "shell", "python_callable", "lambda").
- `idempotency_key`: required by contract (Act II) so that a job
  reclaimed mid-execution after a worker death can be safely re-run
  without duplicating side effects.
- `max_retries` / `retry_count` / `next_retry_at`: drive the
  exponential-backoff retry policy.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Column,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import JobStatus


# Association table for DAG edges: (job depends_on dependency)
job_dependencies = Table(
    "job_dependencies",
    Base.metadata,
    Column(
        "job_id",
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "depends_on_id",
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    # What kind of executor should run this job, e.g. "shell", "python", "lambda".
    job_type: Mapped[str] = mapped_column(String(64), nullable=False, default="shell")

    # Arbitrary JSON payload, interpreted by the relevant executor.
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    # Higher = scheduled first among jobs that are otherwise eligible.
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    status: Mapped[JobStatus] = mapped_column(
        String(32), nullable=False, default=JobStatus.PENDING
    )

    # Required contract: callers must provide a key unique to this
    # *logical* unit of work, so retries/reclaims are safe to re-run.
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)

    # Retry / backoff bookkeeping.
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Ownership: which worker currently holds the claim on this job.
    claimed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workers.id", ondelete="SET NULL"), nullable=True
    )

    # Result / error captured after execution.
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # --- Relationships ---

    # Jobs that THIS job depends on (must succeed before this can run).
    dependencies: Mapped[list["Job"]] = relationship(
        "Job",
        secondary=job_dependencies,
        primaryjoin=(id == job_dependencies.c.job_id),
        secondaryjoin=(id == job_dependencies.c.depends_on_id),
        backref="dependents",
    )

    worker: Mapped["Worker | None"] = relationship("Worker", back_populates="jobs")

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Job id={self.id} name={self.name!r} status={self.status}>"
