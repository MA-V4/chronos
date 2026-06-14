# Chronos Lambda Worker

A serverless burst worker that participates in the same Chronos
orchestration system as the persistent `worker/main.py` workers.

## How it fits

```
┌─────────────────────────────────────┐
│           Chronos Scheduler          │
│   Postgres (jobs) · Redis (locks)    │
└──────────┬──────────────────────────┘
           │  same claiming protocol
    ┌──────┴──────────────────┐
    │                         │
┌───▼────────────┐   ┌────────▼──────────────┐
│ Persistent     │   │ Lambda Burst Workers   │
│ worker/main.py │   │ lambda/handler.py      │
│                │   │                        │
│ Long-running   │   │ One job per invocation │
│ Poll loop      │   │ EventBridge scheduled  │
│ Always on      │   │ Auto-scales to zero    │
└────────────────┘   └────────────────────────┘
```

## Key design decisions

**Same claiming protocol** — Lambda workers use the same Redis
`SET NX EX` lock as persistent workers. There are no special cases
in the scheduler; from Postgres's perspective, a Lambda worker is
just another worker row.

**Same event sourcing** — every Lambda invocation appends the same
`JOB_CLAIMED → JOB_STARTED → JOB_SUCCEEDED/FAILED` event sequence.
The time-travel debugger in Mission Control shows Lambda invocations
in the same timeline as persistent workers.

**Shared worker identity** — all invocations of the same Lambda
function share one `WORKER_NAME`, so the worker list in Mission
Control shows `lambda-burst-worker` as a single row rather than
accumulating thousands of distinct registrations.

**Recovery participation** — Lambda workers run `process_recovery()`
at the start of each invocation, participating in dead worker
detection alongside persistent workers.

## Local testing

The handler runs as a normal Python function — no Lambda runtime needed:

```bash
cd api
python -c "
import asyncio, sys
sys.path.insert(0, '.')
from lambda.handler import _handler_async
result = asyncio.run(_handler_async({}, None))
print(result)
"
```

## Production deployment

Prerequisites:
- RDS Postgres (same VPC as Lambda)
- ElastiCache Redis (same VPC as Lambda)
- SSM Parameters: `/chronos/database-url`, `/chronos/redis-url`

```bash
cd lambda
sam build
sam deploy --guided
```