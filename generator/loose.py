"""Step 5b: lose the settlement grouping on some batches.

Real exports are not always complete. A shop may have only a payments
export, or the `settlement_id` and UTR columns may be empty, and then
nothing says which lines make up a bank credit. Those rows are *loose*:
the only way to link them is to find which group adds up to the credit,
which is what Tier 3 does.

This runs after the answer key has been checked, so the key still knows
the true membership while the files no longer do.
"""

from __future__ import annotations

from .context import GenContext

MIN_ROWS = 2
MAX_ROWS = 40          # Tier 3 limits its own search space too


def apply(ctx: GenContext, key: dict) -> dict:
    rate = ctx.cfg.loose_rate
    key["loose_bank_credits"] = {}
    key["config"]["loose_rate"] = rate
    if rate <= 0:
        return key

    candidates = [
        (bank_id, record)
        for bank_id, record in key["bank_credits"].items()
        if MIN_ROWS <= len(record["members"]) - len(record["held_rows"]) <= MAX_ROWS
    ]
    if not candidates:
        return key

    wanted = max(1, round(len(key["bank_credits"]) * rate))
    chosen = sorted(
        ctx.rng.sample(candidates, min(wanted, len(candidates))),
        key=lambda item: item[0],
    )

    loosened: set[str] = set()
    for bank_id, record in chosen:
        settlement_id = record["settlement_id"]
        members = [
            entity
            for entity in record["members"]
            if entity not in record["held_rows"]
        ]
        for row in ctx.recon:
            if row.settlement_id == settlement_id:
                row.settlement_id = ""
                row.settlement_utr = ""
                loosened.add(row.entity_id)
        key["loose_bank_credits"][bank_id] = {
            "settlement_id": settlement_id,
            "members": members,
            "credit_paise": record["credit_paise"],
            "note": (
                f"the recon rows for {settlement_id} carry no settlement_id or "
                "UTR, so only a subset sum can link them to this credit"
            ),
        }
        record["loose"] = True

    ctx.notes.append(
        f"{len(key['loose_bank_credits'])} bank credits have no settlement "
        f"grouping in the files ({len(loosened)} loose rows)"
    )
    return key
