import uuid

import pytest

from app.models.enums import JobStatus
from app.services.dag import (
    CyclicDependencyError,
    JobNode,
    find_cycle,
    is_eligible,
    resolve_next,
    validate_no_cycles,
)


def make_id() -> uuid.UUID:
    return uuid.uuid4()


def node(job_id, status=JobStatus.PENDING, priority=0, depends_on=()):
    return JobNode(
        id=job_id,
        status=status,
        priority=priority,
        depends_on=frozenset(depends_on),
    )


def test_no_cycle_in_linear_chain():
    a, b, c = make_id(), make_id(), make_id()
    nodes = {
        a: node(a),
        b: node(b, depends_on=[a]),
        c: node(c, depends_on=[b]),
    }
    assert find_cycle(nodes) is None
    validate_no_cycles(nodes)  # should not raise


def test_simple_cycle_detected():
    a, b = make_id(), make_id()
    nodes = {
        a: node(a, depends_on=[b]),
        b: node(b, depends_on=[a]),
    }
    cycle = find_cycle(nodes)
    assert cycle is not None
    with pytest.raises(CyclicDependencyError):
        validate_no_cycles(nodes)


def test_self_dependency_is_a_cycle():
    a = make_id()
    nodes = {a: node(a, depends_on=[a])}
    assert find_cycle(nodes) is not None


def test_diamond_dependency_no_cycle():
    a, b, c, d = make_id(), make_id(), make_id(), make_id()
    nodes = {
        a: node(a),
        b: node(b, depends_on=[a]),
        c: node(c, depends_on=[a]),
        d: node(d, depends_on=[b, c]),
    }
    assert find_cycle(nodes) is None


def test_eligibility_pending_with_no_deps():
    a = make_id()
    nodes = {a: node(a, status=JobStatus.PENDING)}
    assert is_eligible(nodes[a], nodes)


def test_eligibility_blocked_by_unfinished_dependency():
    a, b = make_id(), make_id()
    nodes = {
        a: node(a, status=JobStatus.RUNNING),
        b: node(b, status=JobStatus.PENDING, depends_on=[a]),
    }
    assert not is_eligible(nodes[b], nodes)


def test_eligibility_unblocked_once_dependency_succeeds():
    a, b = make_id(), make_id()
    nodes = {
        a: node(a, status=JobStatus.SUCCEEDED),
        b: node(b, status=JobStatus.PENDING, depends_on=[a]),
    }
    assert is_eligible(nodes[b], nodes)


def test_eligibility_dependency_outside_active_set_assumed_done():
    a, b = make_id(), make_id()
    ghost_dep = make_id()  # not in nodes at all
    nodes = {
        b: node(b, status=JobStatus.PENDING, depends_on=[ghost_dep]),
    }
    assert is_eligible(nodes[b], nodes)


def test_already_running_job_not_eligible_again():
    a = make_id()
    nodes = {a: node(a, status=JobStatus.RUNNING)}
    assert not is_eligible(nodes[a], nodes)


def test_resolve_next_orders_by_priority_descending():
    a, b, c = make_id(), make_id(), make_id()
    nodes = {
        a: node(a, priority=1),
        b: node(b, priority=5),
        c: node(c, priority=3),
    }
    order = resolve_next(nodes)
    assert order == [b, c, a]


def test_resolve_next_diamond_only_root_eligible_first():
    a, b, c, d = make_id(), make_id(), make_id(), make_id()
    nodes = {
        a: node(a, status=JobStatus.PENDING),
        b: node(b, status=JobStatus.PENDING, depends_on=[a]),
        c: node(c, status=JobStatus.PENDING, depends_on=[a]),
        d: node(d, status=JobStatus.PENDING, depends_on=[b, c]),
    }
    assert resolve_next(nodes) == [a]


def test_resolve_next_diamond_branches_eligible_after_root_done():
    a, b, c, d = make_id(), make_id(), make_id(), make_id()
    nodes = {
        a: node(a, status=JobStatus.SUCCEEDED),
        b: node(b, status=JobStatus.PENDING, priority=2, depends_on=[a]),
        c: node(c, status=JobStatus.PENDING, priority=5, depends_on=[a]),
        d: node(d, status=JobStatus.PENDING, depends_on=[b, c]),
    }
    assert resolve_next(nodes) == [c, b]


def test_resolve_next_tie_broken_by_id():
    a, b = sorted([make_id(), make_id()], key=str)
    nodes = {
        a: node(a, priority=1),
        b: node(b, priority=1),
    }
    assert resolve_next(nodes) == [a, b]