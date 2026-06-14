import uuid

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.core.config import settings
from app.services.chaos import (
    command_kill_worker,
    should_die,
    command_partition_worker,
    is_partitioned,
    command_inject_failure,
    consume_failure_injection,
)


@pytest_asyncio.fixture
async def redis():
    client = Redis.from_url(settings.REDIS_URL, decode_responses=True)
    yield client
    await client.aclose()


@pytest.mark.asyncio
async def test_kill_worker_flag(redis):
    worker_id = uuid.uuid4()

    assert await should_die(redis, worker_id) is False

    await command_kill_worker(redis, worker_id)
    assert await should_die(redis, worker_id) is True

    # a different worker is unaffected
    other_worker_id = uuid.uuid4()
    assert await should_die(redis, other_worker_id) is False


@pytest.mark.asyncio
async def test_partition_worker_flag(redis):
    worker_id = uuid.uuid4()

    assert await is_partitioned(redis, worker_id) is False

    await command_partition_worker(redis, worker_id, duration_seconds=60)
    assert await is_partitioned(redis, worker_id) is True


@pytest.mark.asyncio
async def test_inject_failure_is_one_shot(redis):
    job_id = uuid.uuid4()

    # no injection set yet
    assert await consume_failure_injection(redis, job_id) is False

    await command_inject_failure(redis, job_id)

    # first check consumes the flag
    assert await consume_failure_injection(redis, job_id) is True

    # second check finds nothing, flag was cleared
    assert await consume_failure_injection(redis, job_id) is False


@pytest.mark.asyncio
async def test_inject_failure_targets_specific_job(redis):
    job_a = uuid.uuid4()
    job_b = uuid.uuid4()

    await command_inject_failure(redis, job_a)

    assert await consume_failure_injection(redis, job_b) is False
    assert await consume_failure_injection(redis, job_a) is True
