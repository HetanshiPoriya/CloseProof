"""`python -m run --batch data/seed_100` - reconcile one batch.

    make run BATCH=data/seed_100

Seven steps, in one direction: load the files into the fact store, match
what can be matched, verify every proposal, send what is left to the gap
detective, write the exceptions, draft the journal entries, and report.
Only the verifier can let anything reach the outputs - the detective's
explanations go through the same gate as the matches.
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from pathlib import Path

from common.bankcal import BankCalendar
from common.money import rupees
from checks import check_fees
from common.rate_card import RateCard
from detective import Detective, DetectiveResult
from detective.detective import Diagnosis
from detective.llm import LLM
from ingest import load_batch
from match.certificate import CertIds
from match import MatchEngine
from match.index import FactIndex
from match.tier2_rules import load_rules
from learn.classify import CODE as OUTSIDE_CODE
from learn.classify import label, outside_patterns
from learn.rules import learned_rules
from outputs import build_exceptions, build_report, draft_entries, write_outputs
from store import open_store
from verifier import Verifier
from verifier.verify import Verdict


@dataclass(frozen=True)
class Setup:
    """Which parts of CloseProof to run.

    The default is CloseProof. The other setups exist so phase 5 can put
    a number on what each part is worth, and `verify=False` is the one
    that matters most: with the gate off, the same proposals produce
    wrong matches, and the evaluation says how many.
    """

    name: str = "closeproof"
    tiers: tuple[str, ...] = ("tier1", "tier2", "tier3")
    detective: bool = True
    verify: bool = True
    # An LLM adapter to use instead of the one the environment asks for.
    # Only ever supplies wording; see detective/llm.py.
    llm: object | None = None

    @property
    def label(self) -> str:
        return self.name.replace("_", " ")


FULL = Setup()


def reconcile(
    batch_dir: str | Path,
    db_url: str | None = None,
    out_dir: str | Path | None = None,
    rules_path: str | Path | None = None,
    rate_card_path: str | Path | None = None,
    setup: Setup = FULL,
    rules: list | None = None,
):
    """Reconcile one batch. Returns (report, store, queue, journal)."""
    batch = Path(batch_dir)
    started = time.perf_counter()
    run_id = f"RUN-{batch.name}"

    store = open_store(db_url, fresh=True)
    store.start_run(run_id, str(batch))

    # 1. the fact store
    ingested = load_batch(store, batch)
    store.audit("ingest", "loaded", str(batch), ingested.to_json())

    # 2. the match engine: proposals only
    # The hand-written rules, plus any the learner has promoted. A caller
    # may pass an exact list instead, which is how the learner backtests a
    # candidate without writing it to disk first.
    if rules is None:
        rules = load_rules(rules_path) if rules_path else load_rules()
        if rules_path is None:
            rules = rules + learned_rules()
    store.add_rules(
        [
            {
                "rule_id": rule.id,
                "link": rule.link,
                "body": rule.to_json(),
                "source": "config",
                "backtest_score": None,
                "enabled": True,
            }
            for rule in rules
        ]
    )
    index = FactIndex.build(store)
    result = MatchEngine(
        index, rules=rules, cal=BankCalendar.load(), tiers=setup.tiers
    ).run()

    # 3. the verifier gate
    card = RateCard.load(rate_card_path) if rate_card_path else RateCard.load()
    verifier = Verifier(store, batch, rate_card=card)

    accepted: list = []
    rejected: list[tuple] = []
    fee_findings: list[tuple[str, object]] = []
    certificates: list[dict] = []
    matches: list[dict] = []
    decisions: list[tuple[str, str, str, dict]] = []

    def verify_all(proposals: list) -> list:
        """Put proposals through the gate, recording every decision."""
        taken = []
        for proposal in proposals:
            verdict = (
                verifier.verify(proposal) if setup.verify else _unchecked(proposal)
            )
            certificates.append(
                {
                    "cert_id": proposal.cert_id,
                    "claim": proposal.claim,
                    "link": proposal.link,
                    "target_fact": proposal.target_fact,
                    "target_paise": verdict.target_paise,
                    "terms": [t.to_json() for t in proposal.terms],
                    "reasons": proposal.reasons,
                    "proposed_by": proposal.proposed_by,
                    "tier": proposal.tier,
                    "date_window_days": proposal.date_window_days,
                    "verdict": "ACCEPTED" if verdict.accepted else "REJECTED",
                    "failed_check": verdict.failed_check,
                    "detail": verdict.detail or proposal.detail,
                }
            )
            decisions.append(
                (
                    "verifier",
                    "accepted" if verdict.accepted else "rejected",
                    proposal.cert_id,
                    {
                        "claim": proposal.claim,
                        "link": proposal.link,
                        "proposed_by": proposal.proposed_by,
                        "sum_paise": verdict.sum_paise,
                        "target_paise": verdict.target_paise,
                        "failed_check": verdict.failed_check,
                    },
                )
            )
            if verdict.accepted:
                taken.append(proposal)
                accepted.append(proposal)
                matches.append(
                    {
                        "match_id": f"M-{len(matches) + 1:04d}",
                        "link": proposal.link,
                        "left_fact": proposal.left_fact,
                        "right_fact": proposal.right_fact,
                        "cert_id": proposal.cert_id,
                        "tier": proposal.tier,
                    }
                )
                fee_findings.extend(
                    (proposal.cert_id, finding) for finding in verdict.fee_findings
                )
            else:
                rejected.append((proposal, verdict))
        return taken

    verify_all(result.proposals)

    # 4. the gap detective: why the books and the bank differ, proved
    detective = Detective(
        store,
        ids=CertIds("DIAG"),
        cal=BankCalendar.load(),
        llm=setup.llm
        or LLM.from_env(Path(out_dir) / "llm_cache.json" if out_dir else None),
    )
    diagnosed = (
        detective.run(list(accepted), result.leftovers)
        if setup.detective
        else DetectiveResult()
    )
    rescued = verify_all(diagnosed.rescues)
    proved = {p.cert_id for p in verify_all(diagnosed.proposals)}
    diagnosed.stats["rescues_accepted"] = len(rescued)
    diagnosed.stats["diagnoses_certified"] = len(proved)
    store.audit("detective", "explained_gaps", run_id, diagnosed.stats)

    # A diagnosis the verifier refused is not a diagnosis. The gap goes
    # back to being an honest unknown, named once, with the check that
    # failed.
    refused = {
        proposal.cert_id: verdict
        for proposal, verdict in rejected
        if proposal.proposed_by == "detective"
    }
    diagnoses: list = []
    said: set[str] = set()
    for item in diagnosed.diagnoses:
        if item.cert_id and item.cert_id not in proved:
            if item.cert_id in said:
                continue
            said.add(item.cert_id)
            verdict = refused.get(item.cert_id)
            item.status = "UNEXPLAINED"
            item.reason_code = "UNEXPLAINED"
            item.explanation = (
                f"{item.explanation} The verifier would not certify this "
                f"explanation: {getattr(verdict, 'detail', 'no verdict')}"
            )
            item.cert_id = None
        diagnoses.append(item)

    # A finding moves no money, so it has no sum to prove. It still goes
    # through check 5 on its own before anybody reads it.
    for finding in diagnosed.findings:
        problem = verifier.check_reason(
            {"code": finding.reason_code, "rows": finding.rows, "paise": finding.paise}
        )
        if problem:
            store.audit(
                "verifier",
                "refused_finding",
                finding.reason_code,
                {"rows": finding.rows, "why": problem},
            )
            continue
        diagnoses.append(finding)

    store.add_certificates(certificates)
    store.add_matches(matches)
    store.audit_many(decisions)

    # 5. the date-aware fee check, over every settled payment rather than
    #    only the ones that ended up in a match, and the exception queue
    fees = check_fees(store, card)
    from_verifier = {finding.fact_id for _cert, finding in fee_findings}
    standalone = {problem.fact_id for problem in fees.problems}
    if not from_verifier <= standalone:
        raise AssertionError(
            "the verifier and the fee check disagree about "
            + ", ".join(sorted(from_verifier - standalone))
        )
    store.audit("fee_check", "checked_fees", str(batch), fees.to_json())

    # 5. what the learner knows: a credit nothing in this batch explains,
    #    whose description has never belonged to a settlement in any batch
    #    we have seen. Checked, like everything else, before it is shown.
    patterns = outside_patterns()
    labelled: set[str] = set()
    for left in result.leftovers:
        if left.kind != "bank_credit_unmatched" or not patterns:
            continue
        credit = detective.facts.facts.get(left.rows[0])
        if credit is None:
            continue
        found = label(str(credit.key("narration") or ""), patterns)
        if found is None:
            continue
        reason = {
            "code": OUTSIDE_CODE,
            "rows": [credit.fact_id],
            "paise": credit.amount_paise,
        }
        problem = verifier.check_reason(reason)
        if problem:
            store.audit(
                "verifier", "refused_label", found.rule_id,
                {"credit": credit.fact_id, "why": problem},
            )
            continue
        labelled.add(credit.fact_id)
        diagnoses.append(
            Diagnosis(
                status="DIAGNOSED",
                reason_code=OUTSIDE_CODE,
                paise=credit.amount_paise,
                rows=[credit.fact_id],
                explanation=found.why(str(credit.key("line_id") or credit.fact_id)),
                suggested_action=(
                    "Book this to the account it belongs to. CloseProof has "
                    "proved only that no settlement in this batch explains it."
                ),
                link=found.rule_id,
            )
        )

    # A refused match is a failure of the pipeline and the run says so. A
    # refused explanation is not: the gap simply stays an honest unknown,
    # which is the whole point of putting the detective behind the gate.
    refused_matches = [
        (proposal, verdict)
        for proposal, verdict in rejected
        if proposal.proposed_by != "detective"
    ]
    diagnosed.stats["diagnoses_refused"] = len(rejected) - len(refused_matches)

    queue = build_exceptions(
        refused_matches,
        fees.problems,
        [
            left
            for left in detective.suppressed(result.leftovers, rescued)
            if not (set(left.rows) & labelled)
        ],
        diagnoses=diagnoses,
    )
    store.add_exceptions([item.to_record() for item in queue.items])
    store.audit_many(
        [
            (
                "outputs",
                "raised_exception",
                item.exc_id,
                {"reason_code": item.reason_code, "paise": item.paise, "rows": item.rows},
            )
            for item in queue.items
        ]
    )

    # 6. draft journal entries
    unbalanced: list[dict] = []
    journal = draft_entries(
        store, accepted, strict=setup.verify, dropped=unbalanced
    )
    if unbalanced:
        store.audit(
            "outputs",
            "dropped_unbalanced_drafts",
            run_id,
            {"count": len(unbalanced), "entries": unbalanced},
        )

    # 7. the report
    seconds = time.perf_counter() - started
    report = build_report(
        run_id=run_id,
        batch_dir=str(batch),
        seconds=seconds,
        ingest_report=ingested,
        result=result,
        accepted=accepted,
        rejected=refused_matches,
        queue=queue,
        journal=journal,
        store=store,
        fees=fees,
        detective=diagnosed,
        proposed=len(certificates),
        setup=setup.name,
        unbalanced_drafts=len(unbalanced),
    )
    out = Path(out_dir) if out_dir else Path("out") / batch.name
    write_outputs(
        out,
        report=report,
        queue=queue,
        journal=journal,
        certificates=certificates,
        audit_entries=store.audit_entries(),
    )
    report.out_dir = str(out)
    store.finish_run(run_id, report.to_json())
    return report, store, queue, journal


def _unchecked(proposal) -> Verdict:
    """What "no verifier" means: accept the claim as it stands.

    Nothing is looked up, nothing is added up, and the sums are left at
    zero rather than quietly filled in - a run without the gate must not
    be able to show the numbers a gate would have produced.
    """
    return Verdict(proposal.cert_id, True, None, "accepted with no checks at all")


def _print(report, out_dir: Path) -> None:
    print(f"CloseProof run  {report.run_id}")
    print(f"  batch            {report.batch_dir}")
    print(f"  facts            {report.facts} from {report.records} records")
    print(
        f"  proposals        {report.proposals}  accepted {report.accepted}  "
        f"rejected {report.rejected}"
    )
    for link, count in report.matches_by_link.items():
        print(f"    {link:<26} {count}")
    print(f"  by tier          {report.matches_by_tier}")
    print(
        f"  money            bank credited INR "
        f"{rupees(report.money['bank_credited_paise'])}, certified INR "
        f"{rupees(report.money['certified_paise'])}"
    )
    print(f"  exceptions       {sum(report.exceptions_by_status.values())}")
    for reason, count in report.exceptions_by_reason.items():
        print(f"    {reason:<26} {count}")
    print(f"  honest unknowns  {report.unknowns}")
    print(f"  journal drafts   {report.journal_entries}")
    print(
        f"  audit chain      {'intact' if report.audit_chain_intact else 'BROKEN'}"
        f"   {report.seconds}s  {report.records_per_second} records/s"
    )
    print(f"  written to       {out_dir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m run", description="Reconcile a batch")
    parser.add_argument("--batch", default="data/seed_100", help="a generated batch directory")
    parser.add_argument("--db", default=None, help="database URL (default: SQLite file)")
    parser.add_argument("--out", default=None, help="where to write the outputs")
    parser.add_argument("--rules", default=None)
    parser.add_argument("--rate-card", default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    report, store, _, _ = reconcile(
        args.batch,
        db_url=args.db,
        out_dir=args.out,
        rules_path=args.rules,
        rate_card_path=args.rate_card,
    )
    out = Path(args.out) if args.out else Path("out") / Path(args.batch).name
    if not args.quiet:
        _print(report, out)
    store.close()
    return 0 if report.rejected == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
