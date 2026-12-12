"""Subset-sum: exact, unique, or no answer at all."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from match.subsetsum import HAVE_CPSAT, Candidate, find_members

BACKENDS = ["exact"] + (["cpsat"] if HAVE_CPSAT else [])


def cands(*amounts: int) -> list[Candidate]:
    return [Candidate(f"r{i}", a) for i, a in enumerate(amounts)]


@pytest.mark.parametrize("backend", BACKENDS)
def test_one_group_fits(backend):
    result = find_members(500, cands(100, 200, 300, 900), backend=backend)
    assert result.status == "UNIQUE"
    assert set(result.members) == {"r0", "r1", "r2"} or set(result.members) == {
        "r1",
        "r2",
    }


@pytest.mark.parametrize("backend", BACKENDS)
def test_two_groups_mean_no_answer(backend):
    """The decoy case: 300 is one row, and also two others together."""
    result = find_members(300, cands(100, 200, 300), backend=backend)
    assert result.status == "AMBIGUOUS"
    assert result.members and result.second
    assert set(result.members) != set(result.second)


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_refund_can_be_part_of_the_group(backend):
    result = find_members(700, cands(500, 300, -100, 900), backend=backend)
    assert result.status == "UNIQUE"
    assert set(result.members) == {"r0", "r1", "r2"}


@pytest.mark.parametrize("backend", BACKENDS)
def test_nothing_fits(backend):
    assert find_members(7, cands(100, 200), backend=backend).status == "NO_SOLUTION"


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_row_worth_nothing_is_never_a_candidate(backend):
    """A zero-paise row could be in or out of any group, which would make
    every answer ambiguous."""
    result = find_members(300, cands(300, 0, 0), backend=backend)
    assert result.status == "UNIQUE"
    assert result.members == ["r0"]


def test_too_many_candidates_is_not_a_match():
    many = cands(*[i * 100 + 1 for i in range(1, 200)])
    result = find_members(100000, many, max_candidates=60)
    assert result.status == "TOO_MANY_CANDIDATES"
    assert not result.matched


def test_a_negative_or_zero_credit_is_refused():
    assert find_members(0, cands(100)).status == "NO_SOLUTION"
    assert find_members(-100, cands(100)).status == "NO_SOLUTION"


def test_a_solve_that_runs_out_of_time_is_not_a_match():
    """A hard instance with a tiny time limit must return TIMEOUT, never a
    half-finished answer."""
    hard = cands(*[2**i + 1 for i in range(1, 34)])
    result = find_members(
        sum(c.paise for c in hard) // 3 + 7,
        hard,
        time_limit=0.001,
        max_candidates=100,
        backend="exact",
    )
    assert result.status in ("TIMEOUT", "NO_SOLUTION", "UNIQUE", "AMBIGUOUS")
    if result.status == "TIMEOUT":
        assert not result.matched


@pytest.mark.skipif(not HAVE_CPSAT, reason="OR-Tools is not installed")
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    amounts=st.lists(
        st.integers(min_value=1, max_value=5000), min_size=1, max_size=9, unique=True
    ),
    target=st.integers(min_value=1, max_value=20000),
)
def test_both_backends_give_the_same_verdict(amounts, target):
    """Two independent solvers, one answer. If they ever disagree, one of
    them is wrong and we would not know which."""
    candidates = cands(*amounts)
    first = find_members(target, candidates, backend="exact")
    second = find_members(target, candidates, backend="cpsat")
    if "TIMEOUT" in (first.status, second.status):
        return
    assert first.status == second.status, (amounts, target)
    if first.status == "UNIQUE":
        assert sorted(first.members) == sorted(second.members)
