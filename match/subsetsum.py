"""Exact subset-sum, with a uniqueness check.

Sometimes we know a bank credit but not which lines make it up: the
settlement report has rows with no `settlement_id`, or the shop only
exported its payments. Then we must find which group of amounts adds up
to the credit. Research calls this the Subset Sum Matching Problem
(arXiv:2508.19218).

Two things keep this safe:

  - **Uniqueness.** If a second, different group also fits, the answer is
    ambiguous and nothing is matched. This is what defeats a decoy.
  - **A small search space and a time limit.** Candidates come from a
    date window around the credit, and a solve that runs out of time
    returns TIMEOUT, which is not a match either.

Two backends, same answers: an exact depth-first search bounded by a
node budget, which is the default because it gives the same verdict on
any machine, and Google OR-Tools CP-SAT with `CLOSEPROOF_SOLVER=cpsat`. A
property test checks they agree.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Literal, Sequence

try:  # pragma: no cover - depends on the environment
    from ortools.sat.python import cp_model

    HAVE_CPSAT = True
except ImportError:  # pragma: no cover
    cp_model = None
    HAVE_CPSAT = False

Status = Literal["UNIQUE", "AMBIGUOUS", "NO_SOLUTION", "TIMEOUT", "TOO_MANY_CANDIDATES"]

# The design document suggests a two-second limit per solve. Measured on
# the planted batches, every group that is found is found in under a
# millisecond, and the long solves are all cases with no exact answer at
# all - a credit one paisa off, say. Two seconds of proving that cost ten
# times the throughput and matched nothing extra, so the limit is lower
# and the candidate cap tighter. Both are arguments, so both are here.
MAX_CANDIDATES = 30
TIME_LIMIT_SECONDS = 0.5

# The search is bounded by work done, not by the clock. A wall clock
# makes the answer depend on how busy the machine is: the same batch
# scored 100% on an idle laptop and 97.78% on a busy one, because a solve
# that ran out of seconds came back TIMEOUT instead of UNIQUE. A
# reconciliation may not change when the laptop is busy. Measured on the
# planted batches, no instance that has an answer needs more than a few
# thousand nodes, and 200,000 proves the hard ones have none.
NODE_BUDGET = 200_000


@dataclass(frozen=True)
class Candidate:
    """One row that might be part of a credit, and what it pays.

    `paise` is signed: a refund or a debit adjustment pays a negative
    amount, because that is what it does to the credit.
    """

    id: str
    paise: int


@dataclass
class SubsetResult:
    status: Status
    members: list[str] | None = None
    second: list[str] | None = None     # the other group, when ambiguous
    backend: str = ""
    seconds: float = 0.0
    candidates: int = 0

    @property
    def matched(self) -> bool:
        return self.status == "UNIQUE" and bool(self.members)

    def to_json(self) -> dict:
        return {
            "status": self.status,
            "members": list(self.members or []),
            "second": list(self.second or []),
            "backend": self.backend,
            "seconds": round(self.seconds, 4),
            "candidates": self.candidates,
        }


def backend_name() -> str:
    """Which backend to use. The reproducible one, unless asked.

    CP-SAT is the design document's choice and it is still here, held to
    the same answers by a property test. It is not the default, because
    it is bounded by a wall clock: on a busy machine it returns TIMEOUT
    where it would otherwise have returned an answer, and a number that
    moves with the load is not a number worth publishing.
    """
    wanted = os.environ.get("CLOSEPROOF_SOLVER", "").strip().lower()
    if wanted == "cpsat" and HAVE_CPSAT:
        return "cpsat"
    return "exact"


def find_members(
    credit_paise: int,
    candidates: Sequence[Candidate],
    time_limit: float = TIME_LIMIT_SECONDS,
    max_candidates: int = MAX_CANDIDATES,
    backend: str | None = None,
) -> SubsetResult:
    """Which rows add up to this credit, if exactly one group does."""
    # A row worth nothing would make every answer ambiguous, since it
    # could be in or out, so it is never a candidate.
    usable = [c for c in candidates if c.paise != 0]
    if credit_paise <= 0:
        return SubsetResult("NO_SOLUTION", backend="none", candidates=len(usable))
    if len(usable) > max_candidates:
        return SubsetResult(
            "TOO_MANY_CANDIDATES", backend="none", candidates=len(usable)
        )
    most = sum(c.paise for c in usable if c.paise > 0)
    least = sum(c.paise for c in usable if c.paise < 0)
    if not least <= credit_paise <= most:
        return SubsetResult("NO_SOLUTION", backend="none", candidates=len(usable))

    chosen = backend or backend_name()
    started = time.perf_counter()
    if chosen == "cpsat" and HAVE_CPSAT:
        result = _solve_cpsat(credit_paise, usable, time_limit)
    else:
        result = _solve_exact(credit_paise, usable, time_limit)
    result.seconds = time.perf_counter() - started
    result.candidates = len(usable)
    return result


# ------------------------------------------------------------------- CP-SAT


def _solve_cpsat(
    credit_paise: int, candidates: list[Candidate], time_limit: float
) -> SubsetResult:  # pragma: no cover - exercised when ortools is installed
    model = cp_model.CpModel()
    pick = {c.id: model.new_bool_var(c.id) for c in candidates}
    model.add(sum(pick[c.id] * c.paise for c in candidates) == credit_paise)
    model.minimize(sum(pick.values()))     # prefer the simplest explanation

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = 1      # reproducible
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if status == cp_model.UNKNOWN:
            return SubsetResult("TIMEOUT", backend="cpsat")
        return SubsetResult("NO_SOLUTION", backend="cpsat")

    first = [c.id for c in candidates if solver.value(pick[c.id])]

    # Uniqueness: forbid exactly this group and look again.
    model.add(sum(pick[i] for i in first) <= len(first) - 1)
    again = solver.solve(model)
    if again in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        second = [c.id for c in candidates if solver.value(pick[c.id])]
        return SubsetResult("AMBIGUOUS", first, second, backend="cpsat")
    if again == cp_model.UNKNOWN:
        return SubsetResult("TIMEOUT", backend="cpsat")
    return SubsetResult("UNIQUE", first, backend="cpsat")


# -------------------------------------------------------- exact depth first


def _solve_exact(
    credit_paise: int, candidates: list[Candidate], time_limit: float
) -> SubsetResult:
    """Depth-first search with pruning, stopping at the second solution.

    Candidates are sorted largest first, and the most and least the rest
    could still add up to bound the search, so a group that cannot reach
    the target is abandoned at once. Amounts may be negative.
    """
    ordered = sorted(candidates, key=lambda c: (-c.paise, c.id))
    amounts = [c.paise for c in ordered]
    n = len(ordered)

    most = [0] * (n + 1)      # the largest sum the rows from i on can make
    least = [0] * (n + 1)     # and the smallest
    for i in range(n - 1, -1, -1):
        most[i] = most[i + 1] + max(amounts[i], 0)
        least[i] = least[i + 1] + min(amounts[i], 0)

    found: list[list[int]] = []
    nodes = 0
    gave_up = False

    def walk(index: int, remaining: int, picked: list[int]) -> None:
        nonlocal nodes, gave_up
        if gave_up or len(found) >= 2:
            return
        if remaining == 0:
            found.append(list(picked))
            return
        if index >= n or not least[index] <= remaining <= most[index]:
            return
        nodes += 1
        if nodes > NODE_BUDGET:
            gave_up = True
            return
        picked.append(index)                   # take it
        walk(index + 1, remaining - amounts[index], picked)
        picked.pop()
        walk(index + 1, remaining, picked)     # or leave it

    walk(0, credit_paise, [])

    if gave_up and len(found) < 2:
        return SubsetResult("TIMEOUT", backend="exact")
    if not found:
        return SubsetResult("NO_SOLUTION", backend="exact")

    def ids(group: list[int]) -> list[str]:
        return sorted(ordered[i].id for i in group)

    if len(found) >= 2:
        smallest = min(found, key=len)
        other = next(g for g in found if g is not smallest)
        return SubsetResult("AMBIGUOUS", ids(smallest), ids(other), backend="exact")
    return SubsetResult("UNIQUE", ids(found[0]), backend="exact")
