"""The run report: one page per batch, as JSON.

The same JSON feeds the dashboard and the evaluation script, so the
numbers on a slide and the numbers in the repo cannot drift apart.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from common.money import rupees


@dataclass
class RunReport:
    run_id: str
    batch_dir: str
    seconds: float
    records: int
    facts: int
    bad_rows: list[dict] = field(default_factory=list)
    matches_by_link: dict[str, int] = field(default_factory=dict)
    matches_by_tier: dict[str, int] = field(default_factory=dict)
    proposals: int = 0
    accepted: int = 0
    rejected: int = 0
    rejected_detail: list[dict] = field(default_factory=list)
    exceptions_by_reason: dict[str, int] = field(default_factory=dict)
    exceptions_by_status: dict[str, int] = field(default_factory=dict)
    unknowns: int = 0
    money: dict[str, int] = field(default_factory=dict)
    journal_entries: int = 0
    fee_rows_checked: int = 0
    fee_problems: int = 0
    fee_difference_paise: int = 0
    llm_calls: int = 0
    llm_cost_inr: float = 0.0
    audit_chain_intact: bool = True
    detective: dict = field(default_factory=dict)
    setup: str = "closeproof"
    unbalanced_drafts: int = 0

    @property
    def records_per_second(self) -> float:
        return 0.0 if self.seconds <= 0 else round(self.records / self.seconds, 1)

    def to_json(self) -> dict:
        data = asdict(self)
        data["records_per_second"] = self.records_per_second
        data["money_inr"] = {k: rupees(v) for k, v in self.money.items()}
        return data


def build_report(
    run_id: str,
    batch_dir: str,
    seconds: float,
    ingest_report,
    result,
    accepted: list,
    rejected: list,
    queue,
    journal: list,
    store,
    fees=None,
    detective=None,
    proposed: int | None = None,
    setup: str = "closeproof",
    unbalanced_drafts: int = 0,
) -> RunReport:
    by_link: dict[str, int] = {}
    for proposal in accepted:
        by_link[proposal.link] = by_link.get(proposal.link, 0) + 1

    facts = {f.fact_id: f for f in store.facts()}
    bank_credits = [f for f in facts.values() if f.kind == "bank_credit"]
    certified_credits = [
        facts[p.target_fact].amount_paise
        for p in accepted
        if p.link == "settlement->bank_credit"
    ]

    return RunReport(
        run_id=run_id,
        batch_dir=batch_dir,
        seconds=round(seconds, 3),
        records=result.records,
        facts=ingest_report.facts,
        bad_rows=ingest_report.bad_rows,
        matches_by_link=dict(sorted(by_link.items())),
        matches_by_tier=dict(sorted(result.by_tier.items())),
        # every certificate anyone proposed: the tiers' and the
        # detective's, since both go through the same gate
        proposals=len(result.proposals) if proposed is None else proposed,
        accepted=len(accepted),
        rejected=len(rejected),
        rejected_detail=[
            {
                "cert_id": verdict.cert_id,
                "claim": proposal.claim,
                "failed_check": verdict.failed_check,
                "detail": verdict.detail,
            }
            for proposal, verdict in rejected
        ],
        exceptions_by_reason=queue.by_reason(),
        exceptions_by_status=queue.by_status(),
        unknowns=len(queue.unknowns),
        money={
            "bank_credited_paise": sum(f.amount_paise for f in bank_credits),
            "certified_paise": sum(certified_credits),
            "in_exceptions_paise": queue.total_paise(),
        },
        journal_entries=len(journal),
        fee_rows_checked=0 if fees is None else fees.rows_checked,
        fee_problems=0 if fees is None else len(fees.problems),
        fee_difference_paise=0 if fees is None else fees.difference_paise,
        audit_chain_intact=store.audit_chain_is_intact(),
        detective={} if detective is None else detective.stats,
        setup=setup,
        unbalanced_drafts=unbalanced_drafts,
    )
