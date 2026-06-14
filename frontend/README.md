# Chronos

A distributed task orchestrator built from scratch - DAG scheduling, multi-worker execution, chaos engineering, and a fully event-sourced architecture with time-travel debugging.

Built as a portfolio project to demonstrate production-grade distributed systems thinking in Python and React.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                  Mission Control UI                  │
│         React + Vite + TypeScript frontend           │
│   Live orbital DAG · Chaos panel · Time-travel UI   │
└─────────────────┬───────────────────────────────────┘
                  │ REST + WebSocket
┌─────────────────▼───────────────────────────────────┐
│                   FastAPI Backend                    │
│         Async Python · SQLAlchemy · asyncpg          │
│  DAG resolver · Event sourcer · Chaos endpoints      │
└──────┬───────────────────────────┬──────────────────┘
       │                           │
┌──────▼──────┐           ┌───────▼──────┐
│  PostgreSQL  │           │    Redis      │
│  Jobs table  │           │  Locks ·     │
│  Workers     │           │  Heartbeats  │
│  Events log  │           │  Pub/Sub     │
└─────────────┘           └──────────────┘
       ▲
┌──────┴──────┐
│   Workers   │
│  (N nodes)  │
│  Poll · Claim│
│  Execute    │
└─────────────┘
```

---

## Key Features

### DAG Scheduler
Jobs are submitted as graphs with explicit dependency relationships. The resolver uses topological sort with priority ordering - eligible jobs (all dependencies succeeded, not already claimed) are surfaced in descending priority order, with UUID tiebreaking for determinism. Cycle detection runs at submission time via iterative DFS, rejecting invalid graphs before any work is created.

### Distributed Workers
Any number of worker processes can run concurrently. Claiming is race-condition-safe via Redis `SET NX EX` - only one worker can hold a job's lock at a time. Workers send heartbeats to Redis on a configurable interval; any worker can detect and reclaim jobs owned by dead workers (no single point of failure for recovery).

### Chaos Engineering
Three chaos primitives, all triggerable via the Mission Control UI or REST API:
- **Kill worker** - sends a kill flag the worker checks on its next poll cycle
- **Partition worker** - suppresses heartbeats for a configurable duration, simulating a network partition
- **Inject failure** - arms a one-shot flag on a specific job; the next worker to execute it will fail it, exercising the retry/backoff path

### Event Sourcing
Every state transition is recorded as an immutable event before the read model is updated. The `events` table is the source of truth - the `jobs` and `workers` tables are projections. The `replay_events(up_to=datetime)` function can reconstruct the exact system state at any past moment purely from the event log, which powers the time-travel debugger.

A replay equivalence test suite proves correctness: run a live scenario, then replay from the event log and assert the reconstructed state is byte-for-byte identical to what live mutation produced.

### Time-Travel Debugger
The Mission Control UI includes a timeline scrubber. Dragging it backwards calls `GET /replay?up_to=<timestamp>` and reconstructs the orbital DAG at that moment - showing which jobs were running, which had failed, which workers were alive. Scrubbing forward through a chaos event lets you watch the system's resilience response unfold step by step.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy (async), asyncpg |
| Database | PostgreSQL 16 (JSONB event payloads, partial indexes) |
| Cache / Locks | Redis 7 (SET NX EX, pub/sub, keyspace TTLs) |
| Frontend | React 18, TypeScript, Vite |
| Testing | pytest, pytest-asyncio (36 tests, 0 mocks) |
| Infrastructure | Docker Compose |

---

## Project Structure

```
chronos/
├── api/
│   ├── app/
│   │   ├── core/          # config, database, redis
│   │   ├── models/        # SQLAlchemy ORM + enums
│   │   ├── routers/       # FastAPI endpoints
│   │   ├── schemas/       # Pydantic I/O schemas
│   │   └── services/      # dag, locks, heartbeat, events,
│   │                      # projector, replay, recovery, chaos
│   ├── migrations/        # Alembic migrations
│   └── tests/             # 36 integration + unit tests
├── worker/
│   └── main.py            # async worker process
├── frontend/
│   └── src/               # React Mission Control UI
└── docker/
    └── docker-compose.yml # Postgres + Redis
```

---

## Running Locally

**Prerequisites**: Docker Desktop, Python 3.13, Node 18+

```bash
# 1. Start Postgres and Redis
docker compose -f docker/docker-compose.yml up -d

# 2. Install API dependencies and run migrations
cd api
pip install -r requirements.txt
alembic upgrade head

# 3. Start the API
uvicorn app.main:app --reload --port 8000

# 4. Start the frontend
cd ../frontend
npm install
npm run dev

# 5. Start a worker (in a separate terminal)
cd ../worker
python main.py my-worker
```

Open `http://localhost:5173` for Mission Control.

---

## Running Tests

```bash
cd api
python -m pytest tests/ -v
```

36 tests covering: DAG cycle detection and resolution, failure recovery and backoff, chaos primitives, the projector (pure unit tests), and replay equivalence (integration tests against real Postgres proving event sourcing correctness).

---

## Design Decisions

**Why event sourcing?** The retry/orphan/dead-letter state machine is complex enough that bugs in state transitions are hard to detect after the fact. With an immutable event log, every transition is auditable, replayable, and testable in isolation via the projector's pure functions - no mocks, no in-memory fakes, just real events against real Postgres.

**Why Redis for locks instead of Postgres advisory locks?** Heartbeat TTLs and claim locks need to expire automatically when a worker dies - Redis TTL semantics are a natural fit. Postgres advisory locks don't expire on their own and require the connection to stay alive, which is fragile in an async multi-worker setup.

**Why not Celery/Dramatiq/etc?** Building from scratch was the point - understanding what a task queue actually needs to solve (distributed locking, DAG resolution, failure detection, idempotency) rather than treating it as a solved problem.

---

## Portfolio

[mihranali.vercel.app](https://mihranali.vercel.app) · [github.com/MA-V4](https://github.com/MA-V4) · [linkedin.com/in/mihran-ali-7b4300405](https://linkedin.com/in/mihran-ali-7b4300405)