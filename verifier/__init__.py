"""The verifier gate. The only part of CloseProof that can accept a match."""

from .verify import FeeFinding, Verdict, Verifier

__all__ = ["Verifier", "Verdict", "FeeFinding"]
