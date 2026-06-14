import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import JobStatus


class JobCreate(BaseModel):
    """A single job within a submitted graph."""

    # client-assigned id, used only to express dependencies within
    # the same submission - not the real Job.id (that's server-generated)
    ref: str

    name: str
    job_type: str = "shell"
    payload: dict = Field(default_factory=dict)
    priority: int = 0
    max_retries: int = 3
    idempotency_key: str

    depends_on: list[str] = Field(default_factory=list)
    """refs of other jobs in this same submission that must succeed first"""


class GraphSubmission(BaseModel):
    """A batch of jobs submitted together, forming one or more DAGs."""

    jobs: list[JobCreate]


class JobOut(BaseModel):
    id: uuid.UUID
    name: str
    job_type: str
    status: JobStatus
    priority: int
    retry_count: int
    max_retries: int
    result: dict | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    depends_on: list[uuid.UUID] = []

    class Config:
        from_attributes = True


class GraphSubmissionOut(BaseModel):
    """Maps client refs to server-assigned job ids, plus the created jobs."""

    job_ids: dict[str, uuid.UUID]
    jobs: list[JobOut]