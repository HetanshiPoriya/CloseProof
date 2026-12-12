"""The LLM-only baseline: no fact store, no certificates, no verifier.

A model is handed the bank credits and the settlements and asked which
goes with which. This is the thing CloseProof is arguing against, so it
has to be a fair version of it: the same files, the same date windows,
temperature zero, and the answer taken exactly as given.

It needs a provider to run. With none configured the baseline reports
"not run" rather than a made-up number - see `eval/baselines.py`, which
prints that in the table.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from common.money import rupees
from detective.llm import LLM
from ingest import load_batch
from match.index import FactIndex
from store import open_store

from .truth import Truth

WINDOW_DAYS = 7
MAX_CANDIDATES = 12

PROMPT = """You are reconciling a shop's bank statement against its
Razorpay settlement report.

Bank credit:
  date {date}
  amount {amount} paise
  description "{narration}"
  reference "{ref}"

Candidate settlements (date, net amount in paise, UTR):
{candidates}

Which settlement is this credit, if any? Answer with JSON only:
{{"settlement_id": "<id>"}} or {{"settlement_id": null}} if you cannot
tell. Do not explain.
"""


@dataclass
class LLMOnlyResult:
    seed: int
    difficulty: str
    credits: int = 0
    answered: int = 0
    correct: int = 0
    wrong: int = 0
    unknown: int = 0
    calls: int = 0
    wrong_detail: list[dict] = field(default_factory=list)

    @property
    def match_rate(self) -> float:
        return 0.0 if self.credits == 0 else round(100 * self.correct / self.credits, 2)

    def to_json(self) -> dict:
        return {
            "system": "llm_only",
            "seed": self.seed,
            "difficulty": self.difficulty,
            "credits": self.credits,
            "match_rate": self.match_rate,
            "wrong_matches": self.wrong,
            "unknown_count": self.unknown,
            "calls": self.calls,
            "wrong_detail": self.wrong_detail[:20],
        }


class Asker(LLM):
    """The adapter, with the template validator taken out of the way.

    The wording checks in `LLM.templates` exist to stop a model writing a
    number into a sentence. Here the model is being asked for an answer,
    not wording, so this path is separate on purpose - and nothing it
    returns is ever trusted as money: the only thing read out of it is a
    settlement id.
    """

    def ask_json(self, prompt: str) -> dict:
        digest = str(hash(prompt))
        if digest in self._cache:
            raw = self._cache[digest]
        else:
            raw = self._ask(prompt)
            self._cache[digest] = raw
            self._write_cache()
        try:
            answer = json.loads(raw)
        except ValueError:
            return {}
        return answer if isinstance(answer, dict) else {}


def available(provider: str | None = None) -> bool:
    chosen = provider or os.environ.get("CLOSEPROOF_LLM", "none")
    if chosen in ("none", ""):
        return False
    if chosen == "anthropic":
        return bool(os.environ.get("ANTHROPIC_API_KEY"))
    return True


def run(batch_dir: str | Path, llm: LLM | None = None) -> LLMOnlyResult | None:
    """Match every bank credit with a model, and score the answers.

    Returns None when no model is configured, which is how the table
    shows an empty row instead of a guess.
    """
    batch = Path(batch_dir)
    asker = llm or (Asker.from_env() if available() else None)
    if asker is None or not asker.enabled:
        return None

    truth = Truth.load(batch)
    key = json.loads((batch / "answer_key.json").read_text(encoding="utf-8"))
    store = open_store("sqlite+pysqlite:///:memory:", fresh=True)
    load_batch(store, batch)
    index = FactIndex.build(store)

    result = LLMOnlyResult(seed=truth.seed, difficulty=key["config"]["difficulty"])
    groups = index.settlement_list

    for credit in index.bank_credits:
        result.credits += 1
        when = credit.occurred_on
        candidates = [
            group
            for group in groups
            if group.settled_at
            and when
            and abs((group.settled_at - when).days) <= WINDOW_DAYS
        ][:MAX_CANDIDATES]
        if not candidates:
            result.unknown += 1
            continue
        lines = "\n".join(
            f"  {group.settlement_id}  {group.settled_at}  "
            f"{group.expected_credit_paise()}  {sorted(group.utrs)[:1]}"
            for group in candidates
        )
        answer = asker.ask_json(
            PROMPT.format(
                date=when,
                amount=credit.amount_paise,
                narration=credit.key("narration"),
                ref=credit.key("ref_no") or "",
                candidates=lines,
            )
        )
        result.calls += 1
        said = answer.get("settlement_id")
        if not said:
            result.unknown += 1
            continue
        result.answered += 1
        if truth.settlement_of_credit.get(credit.fact_id) == str(said):
            result.correct += 1
        else:
            result.wrong += 1
            result.wrong_detail.append(
                {
                    "credit": credit.fact_id,
                    "amount_inr": rupees(credit.amount_paise),
                    "said": str(said),
                    "truth": truth.settlement_of_credit.get(credit.fact_id),
                }
            )
    store.close()
    return result
