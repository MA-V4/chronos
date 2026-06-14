import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis_client import get_redis
from app.models.job import Job
from app.models.worker import Worker
from app.models.enums import EventType
from app.services.chaos import (
    command_kill_worker,
    command_partition_worker,
    command_inject_failure,
)
from app.services.events import append_event


router = APIRouter(prefix="/chaos", tags=["chaos"])


@router.post("/kill-worker/{worker_id}", status_code=202)
async def kill_worker(worker_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Worker).where(Worker.id == worker_id))
    worker = result.scalar_one_or_none()
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")

    await append_event(db, EventType.CHAOS_KILL_TRIGGERED, worker_id=worker_id, payload={})
    await db.commit()

    redis = get_redis()
    await command_kill_worker(redis, worker_id)
    return {"detail": f"kill command sent to worker {worker.name}"}


@router.post("/partition-worker/{worker_id}", status_code=202)
async def partition_worker(worker_id: uuid.UUID, duration_seconds: int = 30, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Worker).where(Worker.id == worker_id))
    worker = result.scalar_one_or_none()
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")

    await append_event(
        db, EventType.CHAOS_PARTITION_TRIGGERED, worker_id=worker_id,
        payload={"duration_seconds": duration_seconds},
    )
    await db.commit()

    redis = get_redis()
    await command_partition_worker(redis, worker_id, duration_seconds)
    return {"detail": f"worker {worker.name} partitioned for {duration_seconds}s"}


@router.post("/inject-failure/{job_id}", status_code=202)
async def inject_failure(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Job).where(Job.id == job_id))
    job = result.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")

    await append_event(db, EventType.CHAOS_FAILURE_INJECTED, job_id=job_id, payload={})
    await db.commit()

    redis = get_redis()
    await command_inject_failure(redis, job_id)
    return {"detail": f"job {job.name} will fail on next execution"}
