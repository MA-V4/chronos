from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.event import Event
from app.services.replay import replay_events

router = APIRouter(prefix="/replay", tags=["replay"])


@router.get("/range")
async def get_event_range(db: AsyncSession = Depends(get_db)):
    """
    Return the earliest and latest event timestamps, used to set
    the time-travel scrubber's bounds.
    """
    result = await db.execute(
        select(
            func.min(Event.created_at).label("earliest"),
            func.max(Event.created_at).label("latest"),
        )
    )
    row = result.one()
    return {
        "earliest": row.earliest.isoformat() if row.earliest else None,
        "latest": row.latest.isoformat() if row.latest else None,
    }


@router.get("")
async def get_replay(
    up_to: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    cutoff: Optional[datetime] = None
    if up_to is not None:
        cutoff = datetime.fromisoformat(up_to.replace("Z", "+00:00"))

    jobs_by_id, workers_by_id = await replay_events(db, up_to=cutoff)

    jobs = []
    for job_id, state in jobs_by_id.items():
        status = state.get("status", "")
        jobs.append({
            "id": str(job_id),
            "name": state.get("name", ""),
            "status": status.value if hasattr(status, "value") else str(status),
            "retry_count": state.get("retry_count", 0),
            "error": state.get("error"),
            "claimed_by": str(state["claimed_by"]) if state.get("claimed_by") else None,
        })

    workers = []
    for worker_id, state in workers_by_id.items():
        status = state.get("status", "")
        workers.append({
            "id": str(worker_id),
            "name": state.get("name", ""),
            "status": status.value if hasattr(status, "value") else str(status),
            "died_at": state["died_at"].isoformat() if state.get("died_at") else None,
        })

    return {"jobs": jobs, "workers": workers}