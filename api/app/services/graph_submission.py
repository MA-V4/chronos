import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import Job, job_dependencies
from app.models.enums import JobStatus, EventType
from app.schemas.job import GraphSubmission
from app.services.dag import JobNode, CyclicDependencyError, validate_no_cycles
from app.services.events import append_event
from app.services.projector import apply_job_event


async def submit_graph(session: AsyncSession, submission: GraphSubmission) -> dict[str, uuid.UUID]:
    """
    Validate and persist a batch of jobs with inter-dependencies.

    Each job is created by appending a JOB_CREATED event and using the
    projector to derive the row's initial state from that event, so
    the events table and jobs table can never diverge for creation.

    Returns a mapping of client-supplied refs to server-assigned job ids.
    Raises CyclicDependencyError if the submitted graph has a cycle, and
    ValueError if a depends_on ref doesn't exist in the submission.
    """
    refs = {item.ref for item in submission.jobs}

    for item in submission.jobs:
        unknown = set(item.depends_on) - refs
        if unknown:
            raise ValueError(f"job '{item.ref}' depends on unknown ref(s): {unknown}")

    # build placeholder ids so we can run cycle detection before touching the database
    ref_to_id = {ref: uuid.uuid4() for ref in refs}

    nodes: dict[uuid.UUID, JobNode] = {}
    for item in submission.jobs:
        job_id = ref_to_id[item.ref]
        depends_on_ids = frozenset(ref_to_id[r] for r in item.depends_on)
        nodes[job_id] = JobNode(
            id=job_id,
            status=JobStatus.PENDING,
            priority=item.priority,
            depends_on=depends_on_ids,
        )

    validate_no_cycles(nodes)

    # for each job: append a JOB_CREATED event, then derive the row's
    # initial state from that same event via the projector
    jobs_by_ref: dict[str, Job] = {}
    for item in submission.jobs:
        job_id = ref_to_id[item.ref]
        event_payload = {
            "job_id": job_id,
            "name": item.name,
            "job_type": item.job_type,
            "payload": item.payload,
            "priority": item.priority,
            "idempotency_key": item.idempotency_key,
            "max_retries": item.max_retries,
        }

        await append_event(session, EventType.JOB_CREATED, job_id=job_id, payload=event_payload)

        initial_state = apply_job_event(None, EventType.JOB_CREATED, event_payload)
        job = Job(**initial_state)
        session.add(job)
        jobs_by_ref[item.ref] = job

    await session.flush()  # ensure all jobs exist before linking dependencies

    # attach dependency relationships via the association table directly -
    # avoids lazy-loading the dependencies collection, which doesn't work on an async session
    dependency_rows = []
    for item in submission.jobs:
        if not item.depends_on:
            continue
        job_id = ref_to_id[item.ref]
        for dep_ref in item.depends_on:
            dependency_rows.append(
                {"job_id": job_id, "depends_on_id": ref_to_id[dep_ref]}
            )

    if dependency_rows:
        await session.execute(job_dependencies.insert(), dependency_rows)

    await session.commit()

    return ref_to_id
