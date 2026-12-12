"""The match engine: run the tiers cheapest first, and hand on the rest.

Tier 1 joins on keys. Tier 2 applies the rules. Tier 3 (phase 3) will add
subset-sum. Nothing here can accept a match: the engine returns proposed
certificates and leftovers, and the verifier has the last word.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from common.bankcal import BankCalendar

from . import tier1_keys, tier2_rules, tier3_subset
from .certificate import (
    LINK_ORDER_PAYMENT,
    LINK_PAYMENT_SETTLEMENT,
    LINK_SETTLEMENT_BANK,
    CertIds,
    Leftover,
    Proposal,
)
from .index import FactIndex
from .tier2_rules import Rule
from .tier1_keys import TierOutput


@dataclass
class MatchResult:
    proposals: list[Proposal] = field(default_factory=list)
    leftovers: list[Leftover] = field(default_factory=list)
    by_tier: dict[str, int] = field(default_factory=dict)
    records: int = 0

    def proposals_for(self, link: str) -> list[Proposal]:
        return [p for p in self.proposals if p.link == link]


class MatchEngine:
    def __init__(
        self,
        index: FactIndex,
        rules: list[Rule] | None = None,
        cal: BankCalendar | None = None,
        tiers: tuple[str, ...] = ("tier1", "tier2", "tier3"),
    ) -> None:
        self.index = index
        self.rules = rules if rules is not None else tier2_rules.load_rules()
        self.cal = cal or BankCalendar.load()
        # Which tiers to run. A run of CloseProof uses all three; the
        # baselines in phase 5 switch them off one at a time, which is the
        # only way to show what each one is worth.
        self.tiers = tiers
        self.ids = CertIds()

    def run(self) -> MatchResult:
        index = self.index
        empty = TierOutput()
        done = TierOutput()

        first = tier1_keys.run(index, self.ids) if "tier1" in self.tiers else empty
        done.extend(first)

        second = (
            tier2_rules.run(index, self.ids, first, self.rules, self.cal)
            if "tier2" in self.tiers
            else empty
        )
        done.extend(second)

        third = (
            tier3_subset.run(index, self.ids, done) if "tier3" in self.tiers else empty
        )
        done.extend(third)

        leftovers = [
            left
            for left in done.leftovers
            if not self._settled_later(left, done)
        ]
        leftovers.extend(self._still_open(done, leftovers))

        return MatchResult(
            proposals=done.proposals,
            leftovers=leftovers,
            by_tier={
                "tier1": len(first.proposals),
                "tier2": len(second.proposals),
                "tier3": len(third.proposals),
            },
            records=index.record_count(),
        )

    # ------------------------------------------------------------- internals

    def _settled_later(self, left: Leftover, done: TierOutput) -> bool:
        """A case a later tier closed is no longer a leftover."""
        if left.link != LINK_SETTLEMENT_BANK:
            return False
        for row in left.rows:
            if row.startswith(("settlement:", "subset:")):
                if row.split(":", 1)[1] in done.matched_settlements:
                    return True
            elif row in done.matched_bank_credits:
                return True
        return False

    def _still_open(self, done: TierOutput, already: list[Leftover]) -> list[Leftover]:
        """Whatever no tier closed and no earlier leftover already named.

        One broken settlement should produce one exception, not three.
        """
        out: list[Leftover] = []
        index = self.index
        named = {row for left in already for row in left.rows}

        for credit in index.bank_credits:
            if credit.fact_id in done.matched_bank_credits or credit.fact_id in named:
                continue
            out.append(
                Leftover(
                    kind="bank_credit_unmatched",
                    link=LINK_SETTLEMENT_BANK,
                    rows=[credit.fact_id],
                    gap_paise=-credit.amount_paise,
                    reason_code="UNMATCHED_BANK_CREDIT",
                    note=(
                        f"{credit.key('line_id')} credits {credit.amount_paise} "
                        "paise and no settlement explains it"
                    ),
                )
            )

        for group in index.settlement_list:
            if group.settlement_id in done.matched_settlements:
                continue
            if group.subject in named or any(
                row.fact_id in named for row in group.paying_rows
            ):
                continue
            if not group.paying_rows:
                out.append(
                    Leftover(
                        kind="settlement_all_on_hold",
                        link=LINK_SETTLEMENT_BANK,
                        rows=[group.subject] + [r.fact_id for r in group.held_rows],
                        gap_paise=0,
                        note=(
                            f"every line in {group.settlement_id} is on hold, so "
                            "no transfer is due yet"
                        ),
                    )
                )
                continue
            out.append(
                Leftover(
                    kind="settlement_unmatched",
                    link=LINK_SETTLEMENT_BANK,
                    rows=[group.subject] + [r.fact_id for r in group.paying_rows],
                    gap_paise=group.expected_credit_paise(),
                    reason_code="UNMATCHED_SETTLEMENT",
                    note=(
                        f"{group.settlement_id} should have paid "
                        f"{group.expected_credit_paise()} paise and no bank credit "
                        "matches it"
                    ),
                )
            )

        for payment_id in sorted(index.payments):
            payment = index.payments[payment_id]
            if payment.key("order_id") or payment.fact_id in named:
                continue
            out.append(
                Leftover(
                    kind="payment_without_order",
                    link=LINK_ORDER_PAYMENT,
                    rows=[payment.fact_id],
                    gap_paise=-payment.amount_paise,
                    reason_code="ORPHAN_PAYMENT",
                    status="DIAGNOSED",
                    note=(
                        f"{payment_id} was captured for {payment.amount_paise} "
                        "paise but the shop's system has no order for it"
                    ),
                )
            )

        return out
