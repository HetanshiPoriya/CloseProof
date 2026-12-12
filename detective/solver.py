"""Step 3: pick the smallest exact explanation.

Candidates carry signed amounts. The solver chooses which of them to use
so that they add up to the gap exactly, and the same uniqueness check as
Tier 3 applies: if a second, different set of reasons also fits, the case
is ambiguous and every set is shown rather than one of them being picked.

The design document suggests preferring the smallest set - the simplest
true story. Building it showed that the two rules pull against each
other, and uniqueness has to win. If one refund explains the gap and so
do an adjustment and a partial refund together, "fewest" would pick the
refund and be wrong about half the time. CloseProof does not guess, so
both are reported and a person decides. Minimality is still what the
search finds first, so a single reason that fits alone and uniquely is
the common case and reads as simply as intended.

A rounding difference has no row to point at, so a residual of one paisa
either way is allowed, and only when it is claimed as ROUNDING.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from match.subsetsum import Candidate as SumCandidate
from match.subsetsum import SubsetResult, find_members

from .case import Candidate, Case
from .leaks import rounding

# Tried in this order, so an exact answer always beats a rounded one.
RESIDUALS = (0, 1, -1)


@dataclass
class Explanation:
    """What the detective concluded about one gap."""

    status: str                      # EXPLAINED | AMBIGUOUS | UNEXPLAINED
    chosen: list[Candidate] = field(default_factory=list)
    residual_paise: int = 0
    others: list[list[Candidate]] = field(default_factory=list)
    why: str = ""
    considered: int = 0

    @property
    def explained(self) -> bool:
        return self.status == "EXPLAINED"

    @property
    def reasons(self) -> list[dict]:
        return [c.to_reason() for c in self.chosen]

    def to_json(self) -> dict:
        return {
            "status": self.status,
            "residual_paise": self.residual_paise,
            "chosen": [c.to_json() for c in self.chosen],
            "others": [[c.to_json() for c in group] for group in self.others],
            "why": self.why,
            "considered": self.considered,
        }


def explain(case: Case, candidates: list[Candidate]) -> Explanation:
    """Which candidates account for this gap, if exactly one set does."""
    target = case.to_explain_paise
    numbered = {f"c{i}": c for i, c in enumerate(candidates)}
    pool = [SumCandidate(key, c.delta_paise) for key, c in numbered.items()]

    if target == 0 and not candidates:
        return Explanation("EXPLAINED", why="the batch balances; nothing to explain")

    # (residual, members, second group when ambiguous)
    fits: list[tuple[int, list[str], list[str] | None]] = []
    timed_out = False
    for residual in RESIDUALS:
        subtarget = target - residual
        if subtarget == 0:
            # The whole gap is the residual: rounding and nothing else.
            if residual:
                fits.append((residual, [], None))
            continue
        result = _solve(subtarget, pool)
        timed_out = timed_out or result.status in ("TIMEOUT", "TOO_MANY_CANDIDATES")
        if result.status == "UNIQUE":
            fits.append((residual, list(result.members or []), None))
        elif result.status == "AMBIGUOUS":
            fits.append(
                (residual, list(result.members or []), list(result.second or []))
            )

    if not fits:
        why = (
            f"none of the {len(candidates)} candidate reasons add up to the "
            f"gap of {case.gap_paise} paise"
        )
        if timed_out:
            why = (
                f"the search over {len(candidates)} candidate reasons did not "
                "finish inside its limit"
            )
        return Explanation("UNEXPLAINED", why=why, considered=len(candidates))

    groups: list[list[Candidate]] = []
    for residual, members, second in fits:
        groups.append(_with_rounding(case, [numbered[key] for key in members], residual))
        if second is not None:
            groups.append(
                _with_rounding(case, [numbered[key] for key in second], residual)
            )

    if any(group is None for group in groups):
        return Explanation(
            "UNEXPLAINED",
            why="a residual was left that is too large to be a rounding difference",
            considered=len(candidates),
        )

    if len(groups) > 1:
        return Explanation(
            "AMBIGUOUS",
            chosen=groups[0],
            residual_paise=fits[0][0],
            others=groups[1:],
            why=f"{len(groups)} different sets of reasons fit this gap exactly",
            considered=len(candidates),
        )

    residual = fits[0][0]
    chosen = groups[0]
    return Explanation(
        "EXPLAINED",
        chosen=chosen,
        residual_paise=residual,
        why=(
            f"{len(chosen)} reason(s) out of {len(candidates)} candidate(s) add up "
            "to the gap exactly, and no other set does"
        ),
        considered=len(candidates),
    )


def _solve(target: int, pool: list[SumCandidate]) -> SubsetResult:
    """find_members only takes a positive target. Asking it the same
    question with every sign flipped is the same question."""
    if target > 0:
        return find_members(target, pool)
    return find_members(-target, [SumCandidate(c.id, -c.paise) for c in pool])


def _with_rounding(
    case: Case, chosen: list[Candidate], residual: int
) -> list[Candidate] | None:
    """Name the residual as a rounding difference, or refuse it."""
    if not residual:
        return chosen
    extra = rounding.candidate_for(case, residual)
    if extra is None:
        return None
    return chosen + [extra]
