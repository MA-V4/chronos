"""
DAG validation and resolution logic.

This module is intentionally framework-agnostic: it operates on plain
Python data structures (not ORM models or DB sessions), so it can be
unit tested in isolation and reused by both the submission-validation
path and the live scheduler loop.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.models.enums import JobStatus, TERMINAL_JOB_STATUSES


@dataclass(frozen=True)
class JobNode:
    """
   read-only view of a job for graph algorithms.

    `depends_on` holds the IDs of jobs that must reach SUCCEEDED
    before this job becomes eligible to run.
    """
    id: UUID
    status: JobStatus
    priority: int
    depends_on: frozenset[UUID]


class CyclicDependencyError(ValueError):
    """Raised when a job graph contains a dependency cycle."""

    def __init__(self, cycle: list[UUID]):
        self.cycle = cycle
        super().__init__(
            f"Dependency cycle detected: {' -> '.join(str(j) for j in cycle)}"
        )


def find_cycle(nodes: dict[UUID, JobNode]) -> list[UUID] | None:
    """
    Detect a cycle in the dependency graph using iterative DFS.

    Returns the cycle as a list of job IDs (in order) if one exists,
    otherwise None. Iterative (not recursive) to avoid stack-depth
    issues on large graphs.
    """
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[UUID, int] = {node_id: WHITE for node_id in nodes}

    for start_id in nodes:
        if color[start_id] != WHITE:
            continue

        # Each stack frame: (node_id, iterator over its dependencies)
        stack: list[tuple[UUID, iter]] = [(start_id, iter(nodes[start_id].depends_on))]
        color[start_id] = GRAY
        path: list[UUID] = [start_id]

        while stack:
            node_id, dep_iter = stack[-1]
            advanced = False

            for dep_id in dep_iter:
                if dep_id not in nodes:
                    # Dependency references a job outside this graph;
                    # treated as already-satisfied (e.g. a previously
                    # completed job), so it can't participate in a cycle.
                    continue

                if color[dep_id] == GRAY:
                    # Found a back-edge -> cycle. Reconstruct it from `path`.
                    cycle_start = path.index(dep_id)
                    return path[cycle_start:] + [dep_id]

                if color[dep_id] == WHITE:
                    color[dep_id] = GRAY
                    path.append(dep_id)
                    stack.append((dep_id, iter(nodes[dep_id].depends_on)))
                    advanced = True
                    break
                # BLACK: already fully explored, safe to ignore.

            if not advanced:
                color[node_id] = BLACK
                stack.pop()
                path.pop()

    return None


def validate_no_cycles(nodes: dict[UUID, JobNode]) -> None:
    """Raise CyclicDependencyError if the graph contains a cycle."""
    cycle = find_cycle(nodes)
    if cycle is not None:
        raise CyclicDependencyError(cycle)


def is_eligible(node: JobNode, nodes: dict[UUID, JobNode]) -> bool:
    """
    A job is eligible to run when:
      - it is currently PENDING or QUEUED (not already claimed/terminal), and
      - every job it depends on has SUCCEEDED.

    Dependencies not present in `nodes` are assumed to already be
    SUCCEEDED (they're outside the current working set, e.g. an older
    completed job).
    """
    if node.status not in (JobStatus.PENDING, JobStatus.QUEUED):
        return False

    for dep_id in node.depends_on:
        dep = nodes.get(dep_id)
        if dep is None:
            continue
        if dep.status != JobStatus.SUCCEEDED:
            return False

    return True


def resolve_next(nodes: dict[UUID, JobNode]) -> list[UUID]:
    """
    Return the IDs of all currently-eligible jobs, ordered by:
      1. priority (descending) — higher priority first
      2. id (ascending) — stable tiebreaker for deterministic ordering

    The caller (scheduler loop) is responsible for actually claiming
    jobs; this function only computes *eligibility*, since multiple
    jobs may be eligible simultaneously (parallel branches of the DAG).
    """
    eligible = [node for node in nodes.values() if is_eligible(node, nodes)]
    eligible.sort(key=lambda n: (-n.priority, str(n.id)))
    return [n.id for n in eligible]