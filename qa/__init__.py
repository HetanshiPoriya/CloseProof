"""The settlement Q&A: answers built from certificates, or no answer.

The design document asks for a chat box that answers "why did I get
INR 48,820 on 5 Dec instead of INR 50,000?" and says the model may only
answer from certificates and exceptions, through a get_certificate tool,
and must say so when no certificate covers the question.

CloseProof takes that one step further. The answer is not written by a
model at all: it is assembled from the certificate's own terms, with
every amount looked up from the facts the way the verifier looks them
up. A model, when one is configured, may only choose the wording, and
anything it writes passes the same grounding gate - an amount that is
not in the cited certificate is refused and the plain answer is shown
instead. So the Q&A cannot invent a number even if the model tries.
"""

from .ask import Answer, Asked, ask, parse
from .ground import ungrounded_amounts
from .index import Answerable, Line

__all__ = [
    "Answer",
    "Asked",
    "Answerable",
    "Line",
    "ask",
    "parse",
    "ungrounded_amounts",
]
