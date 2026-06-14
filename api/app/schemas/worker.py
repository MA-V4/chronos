import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.enums import WorkerStatus


class WorkerOut(BaseModel):
    id: uuid.UUID
    name: str
    status: WorkerStatus
    registered_at: datetime
    last_heartbeat_at: datetime | None
    died_at: datetime | None

    class Config:
        from_attributes = True
