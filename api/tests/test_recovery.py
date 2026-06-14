import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.services.recovery import compute_backoff_seconds, is_retry_due
from app.models.job import Job
from app.models.enums import JobStatus


def test_backoff_increases_exponentially():
    base = compute_backoff_seconds(1)
    assert compute_backoff_seconds(2) == base * 2
    assert compute_backoff_seconds(3) == base * 4


def test_backoff_matches_formula():
    # base is 2.0 by default
    assert compute_backoff_seconds(1) == 2.0 * (2 ** 1)
    assert compute_backoff_seconds(0) == 2.0 * (2 ** 0)


def make_job(**kwargs) -> Job:
    defaults = dict(
        id=uuid.uuid4(),
        name="test-job",
        job_type="shell",
        payload={},
        priority=0,
        status=JobStatus.PENDING,
        idempotency_key=f"test-{uuid.uuid4()}",
        max_retries=3,
        retry_count=0,
        next_retry_at=None,
    )
    defaults.update(kwargs)
    return Job(**defaults)


@pytest.mark.asyncio
async def test_retry_due_when_no_next_retry_at():
    job = make_job(next_retry_at=None)
    assert await is_retry_due(job) is True


@pytest.mark.asyncio
async def test_retry_not_due_when_in_future():
    job = make_job(next_retry_at=datetime.now(timezone.utc) + timedelta(seconds=60))
    assert await is_retry_due(job) is False


@pytest.mark.asyncio
async def test_retry_due_when_in_past():
    job = make_job(next_retry_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    assert await is_retry_due(job) is True
