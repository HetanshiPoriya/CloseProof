"""The learned rules a run should actually use.

Kept apart from `config/rules.yaml` on purpose: a reader can see at a
glance which rules a person wrote and which CloseProof worked out for
itself, and deleting the learned file loses nothing but the learning.

A rule is used only if the ledger says it was promoted. The YAML file is
the readable copy; the ledger is the history, and the two are written
together.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from match.tier2_rules import Rule, RuleError

LEARNED_PATH = Path(__file__).resolve().parents[1] / "config" / "learned_rules.yaml"


def learned_rules(path: str | Path = LEARNED_PATH) -> list[Rule]:
    """Every promoted rule, or nothing at all if the file is missing."""
    path = Path(path)
    if not path.exists():
        return []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: list[Rule] = []
    for item in raw.get("rules") or []:
        out.append(
            Rule(
                id=item["id"],
                link=item["link"],
                when=dict(item.get("when") or {}),
                require_unique_candidate=bool(
                    item.get("require_unique_candidate", False)
                ),
                description=str(item.get("description", "")),
            )
        )
    ids = [r.id for r in out]
    if len(set(ids)) != len(ids):
        raise RuleError("two learned rules share an id")
    return out


def write_learned(rules: list[dict], path: str | Path = LEARNED_PATH) -> Path:
    """Write the promoted rules back out, readably."""
    path = Path(path)
    header = (
        "# Rules CloseProof learned, written here by `python -m learn`.\n"
        "#\n"
        "# Every rule in this file has been through the same three steps:\n"
        "# proposed from what past batches actually contained, backtested\n"
        "# with the verifier as the only judge of whether the matches it\n"
        "# made were real, and run in shadow mode for three batches with\n"
        "# nothing published. Its evidence and its history are in\n"
        "# learn/ledger.json.\n"
        "#\n"
        "# This file is data, like config/rules.yaml, and it can be edited\n"
        "# or emptied by hand. Nothing here can match anything the verifier\n"
        "# will not certify.\n"
    )
    body = yaml.safe_dump(
        {"version": 1, "rules": rules}, sort_keys=False, default_flow_style=False
    )
    path.write_text(header + body, encoding="utf-8")
    return path
