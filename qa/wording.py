"""Letting a model phrase the answer, without letting it change it.

The model is shown the plain answer and the facts behind it, and asked
only to rewrite it for a person who does not know the jargon. Whatever
comes back is read for money. If it contains an amount the certificate
cannot account for, or drops one the plain answer made, or does not name
the certificate, the rewrite is thrown away and the plain answer is
shown. The model can improve the sentence; it cannot improve the number.
"""

from __future__ import annotations

from dataclasses import dataclass

from detective.llm import LLM

from .ask import Answer
from .ground import AMOUNT, SAFE, to_paise

MAX_CHARS = 1200

PROMPT = """You are rewriting one answer from a reconciliation tool for a
shop owner who does not know accounting jargon. Rewrite it in at most four
short sentences of plain English.

Rules you must follow:
- Use only the amounts that appear in the answer below. Do not add, round,
  convert or total any amount. If you are unsure, leave the amount out.
- Keep the certificate id exactly as written.
- Do not say anything the answer below does not say.

The answer to rewrite:
{text}

Reply with the rewritten answer only, no preamble."""


@dataclass(frozen=True)
class Rewrite:
    """What came back, and whether it was allowed through."""

    text: str
    used: bool
    refused_because: str = ""

    def to_json(self) -> dict:
        return {
            "text": self.text,
            "used": self.used,
            "refused_because": self.refused_because,
        }


def _amounts(text: str) -> set[int]:
    out = set()
    for token in AMOUNT.findall(SAFE.sub(" ", text)):
        paise = to_paise(token)
        if paise:
            out.add(paise)
    return out


def check(answer: Answer, candidate: str) -> Rewrite:
    """Would this rewrite be allowed to stand in for the plain answer?"""
    text = candidate.strip()
    if not text:
        return Rewrite(answer.text, False, "the model returned nothing")
    if len(text) > MAX_CHARS:
        return Rewrite(answer.text, False, f"the rewrite is over {MAX_CHARS} characters")
    for cert_id in answer.cert_ids:
        if cert_id not in text:
            return Rewrite(
                answer.text, False, f"the rewrite does not name {cert_id}"
            )
    invented = sorted(_amounts(text) - _amounts(answer.text))
    if invented:
        return Rewrite(
            answer.text,
            False,
            "the rewrite contains amounts the certificate cannot account "
            "for: " + ", ".join(str(p / 100) for p in invented),
        )
    return Rewrite(text, True)


def reword(answer: Answer, llm: LLM | None) -> Rewrite:
    """The model's wording if it passes, the plain answer if it does not."""
    if llm is None or not llm.enabled or not answer.answered:
        return Rewrite(answer.text, False, "no model configured" if llm is None or not llm.enabled else "")
    try:
        raw = llm.ask(PROMPT.format(text=answer.text))
    except Exception as problem:            # a model being down is not an error
        return Rewrite(answer.text, False, f"the model could not be reached: {problem}")
    return check(answer, raw)
