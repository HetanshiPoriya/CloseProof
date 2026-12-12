"""The gap detective.

It turns "INR 1,180 is missing" into "INR 1,000 fee plus INR 180 GST kept
on pay_0102, which was fully refunded on 3 December".

Code finds the candidates, a solver picks the smallest set that adds up
to the gap exactly, the LLM only ever supplies wording, and the verifier
has the final say. Amounts always come from the data.
"""

from .case import Candidate, Case, Finding
from .detective import Detective, DetectiveResult

__all__ = ["Detective", "DetectiveResult", "Case", "Candidate", "Finding"]
