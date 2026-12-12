"""The match engine: exact keys, then rules, then (phase 3) subset-sum.

No AI anywhere in here. Every tier only *proposes*; nothing in this
package can accept a match.
"""

from .certificate import Leftover, Proposal, Term
from .engine import MatchEngine, MatchResult

__all__ = ["Proposal", "Term", "Leftover", "MatchEngine", "MatchResult"]
