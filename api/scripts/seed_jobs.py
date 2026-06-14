import asyncio
import uuid

from app.core.database import AsyncSessionLocal
from app.models.job import Job
from app.models.enums import JobStatus


async def seed():
    async with AsyncSessionLocal() as session:
        a = Job(
            name="task-a",
            job_type="shell",
            payload={"command": "echo 'A running' && sleep 2"},
            priority=1,
            status=JobStatus.PENDING,
            idempotency_key=f"seed-a-{uuid.uuid4()}",
        )
        b = Job(
            name="task-b",
            job_type="shell",
            payload={"command": "echo 'B running' && sleep 2"},
            priority=1,
            status=JobStatus.PENDING,
            idempotency_key=f"seed-b-{uuid.uuid4()}",
            dependencies=[a],
        )
        c = Job(
            name="task-c",
            job_type="shell",
            payload={"command": "echo 'C running' && sleep 2"},
            priority=5,
            status=JobStatus.PENDING,
            idempotency_key=f"seed-c-{uuid.uuid4()}",
            dependencies=[a],
        )
        d = Job(
            name="task-d",
            job_type="shell",
            payload={"command": "echo 'D running'"},
            priority=1,
            status=JobStatus.PENDING,
            idempotency_key=f"seed-d-{uuid.uuid4()}",
            dependencies=[b, c],
        )

        session.add_all([a, b, c, d])
        await session.commit()
        print("seeded jobs:", a.id, b.id, c.id, d.id)


if __name__ == "__main__":
    asyncio.run(seed())