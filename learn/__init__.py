"""The rule learner.

CloseProof starts with two hand-written rules. Everything else it knows
about a particular shop's bank feed it has to learn from that feed, and
the point of this package is that it learns in a way a person can audit:

  - **observe** past batches and write down what is actually there
  - **propose** rules as data, in the same YAML shape a human would write
  - **backtest** each candidate on past batches, with the verifier as the
    only judge of whether a match it makes is real
  - **shadow** it for three batches, counting what it would have done
    without publishing any of it
  - **promote** it only then, into `config/learned_rules.yaml`, with its
    evidence and its score beside it

The answer key is never read. A learned rule is accepted because the
verifier certified what it proposed and the trap set still refuses every
decoy - not because a score went up.
"""

from .ledger import Ledger, LedgerEntry
from .observe import Evidence, observe
from .propose import Candidate, propose

__all__ = [
    "Evidence",
    "observe",
    "Candidate",
    "propose",
    "Ledger",
    "LedgerEntry",
]
