"""ROUNDING: the credit is a paisa away from everything the rows can
explain. Small enough that a tolerance would hide it, which is exactly
why CloseProof reports it and never widens its arithmetic.

There is no row to point at for a rounding difference, so this is the one
reason that may leave a residual in a certificate. The verifier allows it
only for this code, only up to one paisa, and only when the certificate
says so out loud.
"""

from __future__ import annotations

from ..case import Candidate, Case

code = "ROUNDING"
MAX_PAISE = 1


def candidate_for(case: Case, residual_paise: int) -> Candidate | None:
    """A rounding claim for a residual of one paisa either way."""
    if residual_paise == 0 or abs(residual_paise) > MAX_PAISE:
        return None
    direction = "more" if residual_paise > 0 else "less"
    return Candidate(
        code=code,
        rows=[case.credit_fact] if case.credit_fact else [],
        paise=abs(residual_paise),
        delta_paise=residual_paise,
        terms=[],
        evidence=(
            f"the credit is {abs(residual_paise)} paisa {direction} than every "
            "row in the settlement adds up to, which is a rounding difference"
        ),
    )
