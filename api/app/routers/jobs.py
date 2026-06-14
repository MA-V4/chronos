import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.models.job import Job
from app.models.enums import JobStatus, TERMINAL_JOB_STATUSES
from app.schemas.job import GraphSubmission, GraphSubmissionOut, JobOut
from app.services.dag import CyclicDependencyError
from app.services.graph_submission import submit_graph

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _to_job_out(job: Job) -> JobOut:
    """
    Build a JobOut including depends_on, which is derived from the
    dependencies relationship rather than a plain column.

    Callers must have eager-loaded job.dependencies (selectinload),
    since accessing it lazily on an async session raises MissingGreenlet.
    """
    out = JobOut.model_validate(job)
    out.depends_on = [dep.id for dep in job.dependencies]
    return out


@router.post("", response_model=GraphSubmissionOut, status_code=201)
async def create_jobs(submission: GraphSubmission, db: AsyncSession = Depends(get_db)):
    try:
        ref_to_id = await submit_graph(db, submission)
    except CyclicDependencyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    result = await db.execute(
        select(Job).options(selectinload(Job.dependencies)).where(Job.id.in_(ref_to_id.values()))
    )
    jobs = result.scalars().all()
    return GraphSubmissionOut(
        job_ids=ref_to_id,
        jobs=[_to_job_out(job) for job in jobs],
    )


@router.get("", response_model=list[JobOut])
async def list_jobs(status: JobStatus | None = None, db: AsyncSession = Depends(get_db)):
    query = select(Job).options(selectinload(Job.dependencies))
    if status is not None:
        query = query.where(Job.status == status)
    query = query.order_by(Job.created_at.desc())
    result = await db.execute(query)
    jobs = result.scalars().all()
    return [_to_job_out(job) for job in jobs]


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Job).options(selectinload(Job.dependencies)).where(Job.id == job_id)
    )
    job = result.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return _to_job_out(job)


@router.post("/{job_id}/cancel", response_model=JobOut)
async def cancel_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Job).options(selectinload(Job.dependencies)).where(Job.id == job_id)
    )
    job = result.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    if job.status in TERMINAL_JOB_STATUSES:
        raise HTTPException(status_code=409, detail=f"job is already {job.status}, cannot cancel")
    job.status = JobStatus.CANCELLED
    await db.commit()
    return _to_job_out(job)