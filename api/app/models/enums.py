"""
Shared enums for Chronos.

These are used across models, schemas, and the scheduler/resolver logic,
so they live in one place to avoid drift between layers.
"""

import enum


class JobStatus(str, enum.Enum):
    """Lifecycle states for a single job."""

    # Waiting on dependencies and/or not yet eligible to run.
    PENDING = "pending"
    # All dependencies satisfied, eligible to be claimed by a worker.
    QUEUED = "queued"
    # A worker has claimed this job via a Redis lock but not yet started it.
    CLAIMED = "claimed"
    # A worker is actively executing this job.
    RUNNING = "running"
    # Job finished successfully.
    SUCCEEDED = "succeeded"
    # Job failed but has retries remaining; will be re-queued after backoff.
    RETRYING = "retrying"
    # Job failed and exhausted its retry budget.
    FAILED = "failed"
    # Job exceeded max retries and is parked for manual inspection (Act II).
    DEAD_LETTER = "dead_letter"
    # Job was claimed/running but its worker died; awaiting reassignment.
    ORPHANED = "orphaned"
    # Job was cancelled by a user before completion.
    CANCELLED = "cancelled"


class WorkerStatus(str, enum.Enum):
    """Liveness states for a worker process."""

    ALIVE = "alive"
    # Missed heartbeats but not yet declared dead (grace period).
    SUSPECT = "suspect"
    DEAD = "dead"


class EventType(str, enum.Enum):
    """
    Every kind of state change Chronos records in the events table.

    The events table is the source of truth; jobs and workers are
    projections rebuilt by folding these events in order.
    """

    JOB_CREATED = "job_created"
    JOB_CLAIMED = "job_claimed"
    JOB_STARTED = "job_started"
    JOB_SUCCEEDED = "job_succeeded"
    JOB_FAILED = "job_failed"
    JOB_ORPHANED = "job_orphaned"
    JOB_RETRIED = "job_retried"
    JOB_DEAD_LETTERED = "job_dead_lettered"
    JOB_CANCELLED = "job_cancelled"

    WORKER_REGISTERED = "worker_registered"
    WORKER_HEARTBEAT_LOST = "worker_heartbeat_lost"
    WORKER_RECOVERED = "worker_recovered"

    CHAOS_KILL_TRIGGERED = "chaos_kill_triggered"
    CHAOS_PARTITION_TRIGGERED = "chaos_partition_triggered"
    CHAOS_FAILURE_INJECTED = "chaos_failure_injected"


# Terminal states from which a job cannot transition further
# (except DEAD_LETTER, which is itself terminal).
TERMINAL_JOB_STATUSES = frozenset(
    {
        JobStatus.SUCCEEDED,
        JobStatus.FAILED,
        JobStatus.DEAD_LETTER,
        JobStatus.CANCELLED,
    }
)

# States in which a job is considered "owned" by a worker, and therefore
# eligible to become ORPHANED if that worker dies.
WORKER_OWNED_JOB_STATUSES = frozenset(
    {
        JobStatus.CLAIMED,
        JobStatus.RUNNING,
    }
)
