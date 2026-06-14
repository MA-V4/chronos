import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.models.enums import EventType, JobStatus, WorkerStatus
from app.services.projector import apply_job_event, apply_worker_event


def test_job_created_from_nothing():
    job_id = uuid.uuid4()
    payload = {
        "job_id": job_id,
        "name": "task-a",
        "job_type": "shell",
        "payload": {"command": "echo hi"},
        "priority": 1,
        "idempotency_key": "key-a",
        "max_retries": 3,
    }
    state = apply_job_event(None, EventType.JOB_CREATED, payload)

    assert state["id"] == job_id
    assert state["status"] == JobStatus.PENDING
    assert state["retry_count"] == 0
    assert state["claimed_by"] is None


def test_applying_non_created_event_to_nothing_raises():
    with pytest.raises(ValueError):
        apply_job_event(None, EventType.JOB_CLAIMED, {"worker_id": uuid.uuid4()})


def test_create_claim_start_succeed_sequence():
    job_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    state = apply_job_event(None, EventType.JOB_CREATED, {
        "job_id": job_id, "name": "task-a", "job_type": "shell",
        "payload": {}, "priority": 1, "idempotency_key": "k1", "max_retries": 3,
    })

    state = apply_job_event(state, EventType.JOB_CLAIMED, {"worker_id": worker_id})
    assert state["status"] == JobStatus.CLAIMED
    assert state["claimed_by"] == worker_id

    state = apply_job_event(state, EventType.JOB_STARTED, {"started_at": now})
    assert state["status"] == JobStatus.RUNNING
    assert state["started_at"] == now

    state = apply_job_event(state, EventType.JOB_SUCCEEDED, {
        "finished_at": now, "result": {"returncode": 0},
    })
    assert state["status"] == JobStatus.SUCCEEDED
    assert state["result"] == {"returncode": 0}
    assert state["error"] is None


def test_fail_retry_then_succeed_sequence():
    job_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    retry_time = now + timedelta(seconds=4)

    state = apply_job_event(None, EventType.JOB_CREATED, {
        "job_id": job_id, "name": "task-a", "job_type": "shell",
        "payload": {}, "priority": 1, "idempotency_key": "k1", "max_retries": 3,
    })
    state = apply_job_event(state, EventType.JOB_CLAIMED, {"worker_id": worker_id})
    state = apply_job_event(state, EventType.JOB_STARTED, {"started_at": now})

    # first attempt fails
    state = apply_job_event(state, EventType.JOB_FAILED, {
        "finished_at": now, "error": "boom", "result": {"returncode": 1},
    })
    assert state["status"] == JobStatus.FAILED
    assert state["error"] == "boom"

    # requeued with backoff
    state = apply_job_event(state, EventType.JOB_RETRIED, {
        "retry_count": 1, "next_retry_at": retry_time,
    })
    assert state["status"] == JobStatus.PENDING
    assert state["claimed_by"] is None
    assert state["retry_count"] == 1
    assert state["next_retry_at"] == retry_time

    # second attempt, different worker, succeeds
    worker_id_2 = uuid.uuid4()
    state = apply_job_event(state, EventType.JOB_CLAIMED, {"worker_id": worker_id_2})
    state = apply_job_event(state, EventType.JOB_STARTED, {"started_at": retry_time})
    state = apply_job_event(state, EventType.JOB_SUCCEEDED, {
        "finished_at": retry_time, "result": {"returncode": 0},
    })

    assert state["status"] == JobStatus.SUCCEEDED
    assert state["claimed_by"] == worker_id_2
    assert state["retry_count"] == 1
    assert state["error"] is None


def test_orphan_then_dead_letter_sequence():
    job_id = uuid.uuid4()
    worker_id = uuid.uuid4()

    state = apply_job_event(None, EventType.JOB_CREATED, {
        "job_id": job_id, "name": "task-a", "job_type": "shell",
        "payload": {}, "priority": 1, "idempotency_key": "k1", "max_retries": 1,
    })
    state = apply_job_event(state, EventType.JOB_CLAIMED, {"worker_id": worker_id})
    state = apply_job_event(state, EventType.JOB_STARTED, {"started_at": datetime.now(timezone.utc)})

    state = apply_job_event(state, EventType.JOB_ORPHANED, {})
    assert state["status"] == JobStatus.ORPHANED
    assert state["claimed_by"] is None

    state = apply_job_event(state, EventType.JOB_DEAD_LETTERED, {"retry_count": 2})
    assert state["status"] == JobStatus.DEAD_LETTER
    assert state["retry_count"] == 2
    assert state["next_retry_at"] is None


def test_cancelled_job():
    job_id = uuid.uuid4()
    state = apply_job_event(None, EventType.JOB_CREATED, {
        "job_id": job_id, "name": "task-a", "job_type": "shell",
        "payload": {}, "priority": 1, "idempotency_key": "k1", "max_retries": 1,
    })
    state = apply_job_event(state, EventType.JOB_CANCELLED, {})
    assert state["status"] == JobStatus.CANCELLED


def test_chaos_event_is_noop_for_job_state():
    job_id = uuid.uuid4()
    state = apply_job_event(None, EventType.JOB_CREATED, {
        "job_id": job_id, "name": "task-a", "job_type": "shell",
        "payload": {}, "priority": 1, "idempotency_key": "k1", "max_retries": 1,
    })
    unchanged = apply_job_event(state, EventType.CHAOS_FAILURE_INJECTED, {})
    assert unchanged == state


def test_worker_registered_from_nothing():
    worker_id = uuid.uuid4()
    state = apply_worker_event(None, EventType.WORKER_REGISTERED, {
        "worker_id": worker_id, "name": "worker-1",
    })
    assert state["id"] == worker_id
    assert state["status"] == WorkerStatus.ALIVE
    assert state["died_at"] is None


def test_worker_heartbeat_lost_then_recovered():
    worker_id = uuid.uuid4()
    died_at = datetime.now(timezone.utc)

    state = apply_worker_event(None, EventType.WORKER_REGISTERED, {
        "worker_id": worker_id, "name": "worker-1",
    })

    state = apply_worker_event(state, EventType.WORKER_HEARTBEAT_LOST, {"died_at": died_at})
    assert state["status"] == WorkerStatus.DEAD
    assert state["died_at"] == died_at

    # re-registering revives it
    state = apply_worker_event(state, EventType.WORKER_REGISTERED, {
        "worker_id": worker_id, "name": "worker-1",
    })
    assert state["status"] == WorkerStatus.ALIVE
    assert state["died_at"] is None


def test_applying_non_registered_event_to_nothing_raises():
    with pytest.raises(ValueError):
        apply_worker_event(None, EventType.WORKER_HEARTBEAT_LOST, {"died_at": datetime.now(timezone.utc)})