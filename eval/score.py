"""`make eval` - run CloseProof on planted batches and score it honestly.

Rules for honest reporting, from the design document:

  - report the worst seed beside the average
  - show the full exception list in the repo, not a summary
  - never tune on the test seeds: develop on 1-10, report on 100-104

Phase 2 scores one system, CloseProof with Tiers 1-2. Phase 5 adds the
four it is compared against; the table already has a column for it.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from common.money import rupees
from generator import GENERATOR_VERSION, source_fingerprint
from generator.chaos import REASON_CODES
from generator.config import GenConfig
from generator.generate import generate
from run import FULL, Setup, reconcile

from .truth import Truth, fact_ids_for

# The whole system: the three tiers, the verifier and the gap detective.
# Phase 5 adds the cut-down systems it is compared against, each with its
# own name here.
SYSTEM = "closeproof"
REPORT_SEEDS = (100, 101, 102, 103, 104)
RESULTS_DIR = Path("eval/results")


@dataclass
class LinkScore:
    link: str
    truth: int = 0
    certified: int = 0
    correct: int = 0
    wrong: int = 0
    wrong_detail: list[dict] = field(default_factory=list)

    @property
    def match_rate(self) -> float:
        return 0.0 if self.truth == 0 else round(100 * self.correct / self.truth, 2)


@dataclass
class SeedScore:
    seed: int
    difficulty: str
    records: int
    seconds: float
    system: str = SYSTEM
    links: dict[str, LinkScore] = field(default_factory=dict)
    by_tier: dict[str, int] = field(default_factory=dict)
    traps: int = 0
    traps_survived: int = 0
    unknowns: list[dict] = field(default_factory=list)
    exceptions: int = 0
    rejected: int = 0
    refused_explanations: int = 0
    labels: int = 0
    wrong_labels: list[dict] = field(default_factory=list)
    diagnosis: dict[str, dict] = field(default_factory=dict)
    money: dict[str, int] = field(default_factory=dict)
    audit_chain_intact: bool = True
    out_dir: str = ""

    @property
    def wrong_matches(self) -> int:
        return sum(link.wrong for link in self.links.values())

    @property
    def match_rate(self) -> float:
        """The headline link: settlement to bank credit."""
        return self.links["settlement->bank_credit"].match_rate

    @property
    def trap_score(self) -> float:
        return 0.0 if self.traps == 0 else round(100 * self.traps_survived / self.traps, 2)

    @property
    def records_per_second(self) -> float:
        return 0.0 if self.seconds <= 0 else round(self.records / self.seconds, 1)

    def to_json(self) -> dict:
        data = asdict(self)
        data["links"] = {
            name: {**asdict(link), "match_rate": link.match_rate}
            for name, link in self.links.items()
        }
        data.update(
            {
                "system": SYSTEM,
                "match_rate": self.match_rate,
                "wrong_matches": self.wrong_matches,
                "trap_score": self.trap_score,
                "records_per_second": self.records_per_second,
                "unknown_count": len(self.unknowns),
            }
        )
        return data


def score_batch(
    batch_dir: str | Path,
    out_dir: str | Path | None = None,
    setup: Setup = FULL,
) -> SeedScore:
    """Reconcile a batch and score the result against its answer key.

    Each scored batch gets its own SQLite file beside its outputs. They
    used to share the default store, and two runs at once - `make eval`
    in one window and `make test` in another - would collide on a
    certificate id and fail with a constraint error that said nothing
    about what had happened.
    """
    batch = Path(batch_dir)
    truth = Truth.load(batch)
    db_url = None
    if out_dir is not None:
        facts = Path(out_dir) / "facts.db"
        facts.parent.mkdir(parents=True, exist_ok=True)
        db_url = f"sqlite+pysqlite:///{facts.as_posix()}"
    report, store, queue, _journal = reconcile(
        batch, out_dir=out_dir, db_url=db_url, setup=setup
    )
    matches = store.matches()
    key = json.loads((batch / "answer_key.json").read_text(encoding="utf-8"))

    score = SeedScore(
        seed=truth.seed,
        difficulty=key["config"]["difficulty"],
        records=report.records,
        seconds=report.seconds,
        exceptions=sum(report.exceptions_by_status.values()),
        rejected=report.rejected,
        audit_chain_intact=report.audit_chain_intact,
        out_dir=getattr(report, "out_dir", ""),
        system=setup.name,
        refused_explanations=int(
            (report.detective or {}).get("diagnoses_refused", 0)
        ),
    )
    score.by_tier = dict(report.matches_by_tier)
    certificates = {c["cert_id"]: c for c in store.certificates(verdict="ACCEPTED")}

    # ---- link 1: order to payment, truth straight from payments.csv
    link1 = LinkScore("order->payment", truth=len(truth.order_of_payment))
    for match in matches:
        if match["link"] != "order->payment":
            continue
        link1.certified += 1
        if truth.order_of_payment.get(match["right_fact"]) == match["left_fact"]:
            link1.correct += 1
        else:
            link1.wrong += 1
            link1.wrong_detail.append(match)

    # ---- link 2: payment to settlement line
    link2 = LinkScore("payment->settlement_line", truth=len(truth.settled_payments))
    for match in matches:
        if match["link"] != "payment->settlement_line":
            continue
        link2.certified += 1
        if truth.payment_of_recon_row.get(match["right_fact"]) == match["left_fact"]:
            link2.correct += 1
        else:
            link2.wrong += 1
            link2.wrong_detail.append(match)

    # ---- link 3: settlement to bank credit, the one the answer key holds
    link3 = LinkScore("settlement->bank_credit", truth=truth.true_credits)
    for match in matches:
        if match["link"] != "settlement->bank_credit":
            continue
        link3.certified += 1
        if _link3_is_right(truth, certificates, match):
            link3.correct += 1
        else:
            link3.wrong += 1
            link3.wrong_detail.append(match)

    for link in (link1, link2, link3):
        score.links[link.link] = link

    # ---- traps: a trap is survived when no wrong match touches its rows
    wrong_rows: set[str] = set()
    for link in score.links.values():
        for match in link.wrong_detail:
            wrong_rows |= {match["left_fact"], match["right_fact"]}
    score.traps = len(truth.traps)
    for trap in truth.traps:
        touched = set()
        for row in trap["rows"]:
            touched |= fact_ids_for(row)
        if not (touched & wrong_rows):
            score.traps_survived += 1

    # ---- diagnosis, per reason code, counted honestly
    raised = [item.to_json() for item in queue.items]
    score.diagnosis = _diagnosis(truth, raised)

    # ---- learned labels: a credit called "not a settlement" had better
    #      not be one. This is the only place the answer key is allowed to
    #      check the learner, and it is a check, not a reward.
    for item in raised:
        if item["reason_code"] != "OUTSIDE_RAZORPAY":
            continue
        score.labels += 1
        for row in item["rows"]:
            settlement = truth.settlement_of_credit.get(row)
            if settlement:
                score.wrong_labels.append(
                    {
                        "exc_id": item["exc_id"],
                        "credit": row,
                        "truth": settlement,
                        "explanation": item["explanation"],
                    }
                )

    # ---- honest unknowns, listed in full
    score.unknowns = [
        {
            "exc_id": item["exc_id"],
            "status": item["status"],
            "reason_code": item["reason_code"],
            "amount_inr": item["amount_inr"],
            "rows": item["rows"],
            "explanation": item["explanation"],
            "expected": _expected_for(truth, item),
        }
        for item in raised
        if item["status"] in ("UNEXPLAINED", "AMBIGUOUS")
    ]

    score.money = {
        "bank_credited_paise": report.money["bank_credited_paise"],
        "certified_paise": report.money["certified_paise"],
        "true_gap_paise": truth.totals.get("total_gap_paise", 0),
    }
    store.close()
    return score


def _link3_is_right(truth: Truth, certificates: dict, match: dict) -> bool:
    """Was this bank credit matched to the right thing?

    Tiers 1 and 2 name a settlement, so the answer key's settlement for
    that credit decides it. Tier 3 names a group of rows instead, because
    the files no longer say which settlement they belong to, so the rows
    themselves have to be the right ones - all of them, and nothing else.
    """
    subject = match["left_fact"]
    if subject.startswith("settlement:"):
        claimed = subject.split(":", 1)[1]
        return truth.settlement_of_credit.get(match["right_fact"]) == claimed

    wanted = truth.loose_members.get(match["right_fact"])
    if not wanted:
        return False
    cert = certificates.get(match["cert_id"])
    if cert is None:
        return False
    claimed_rows = {term["fact_id"] for term in cert["terms"]}
    return claimed_rows == wanted


def _diagnosis(truth: Truth, raised: list[dict]) -> dict[str, dict]:
    """Per reason code: how many planted problems were named correctly.

    Phase 2 can prove five codes from keys and the rate card. The rest
    wait for the gap detective, and are reported as not yet diagnosed
    rather than quietly left out.
    """
    out: dict[str, dict] = {
        code: {"planted": 0, "diagnosed": 0, "wrongly_named": 0}
        for code in REASON_CODES
    }
    used: set[str] = set()
    for item in truth.planted:
        code = item["code"]
        out[code]["planted"] += 1
        wanted = _rows_of(truth, item)
        for exception in raised:
            if exception["exc_id"] in used or exception["reason_code"] != code:
                continue
            if set(exception["rows"]) & wanted:
                out[code]["diagnosed"] += 1
                used.add(exception["exc_id"])
                break

    planted_rows: dict[str, set[str]] = {}
    for item in truth.planted:
        planted_rows.setdefault(item["code"], set()).update(_rows_of(truth, item))
    for exception in raised:
        code = exception["reason_code"]
        if code not in out or exception["exc_id"] in used:
            continue
        if not (set(exception["rows"]) & planted_rows.get(code, set())):
            out[code]["wrongly_named"] += 1
    return out


def _rows_of(truth: Truth, planted: dict) -> set[str]:
    """Every fact id that would count as naming this planted problem.

    Some problems sit on a row - a refund, a dispute. Others sit on the
    batch as a whole: a late credit, an unreadable bank description, a
    paisa of rounding. The answer key names those with the settlement id,
    and a diagnosis may point at any of that batch's own facts, so those
    count too. A problem named on a row is never widened like this.
    """
    wanted: set[str] = set()
    for row in planted["rows"]:
        wanted |= fact_ids_for(row)
        if row.startswith("setl_"):
            wanted |= truth.facts_of_settlement.get(row, set())
    return wanted


def _expected_for(truth: Truth, item: dict) -> str:
    """What the answer key says about an unknown, so the list reads clearly.

    For the report only. CloseProof never sees it.
    """
    rows = set(item["rows"])
    if rows & truth.non_razorpay_credits:
        return "correct: this credit is not a Razorpay settlement"

    hits = []
    for planted in truth.planted:
        wanted: set[str] = set()
        for row in planted["rows"]:
            wanted |= fact_ids_for(row)
        if rows & wanted or f"settlement:{planted['settlement_id']}" in rows:
            hits.append(planted)
    if not hits:
        return "no planted problem on these rows"

    exact = [h for h in hits if abs(h["paise"]) == abs(item["paise"])]
    if len(exact) == 1:
        return f"planted {exact[0]['code']} ({rupees(exact[0]['paise'])})"
    codes = sorted({h["code"] for h in hits})
    return "planted on this settlement: " + ", ".join(codes)


# ------------------------------------------------------------------- the CLI


def _batch_for(seed: int, n: int, difficulty: str, days: int) -> Path:
    """A batch for this setting, made if it is not already there.

    A batch left over from an older generator is made again: scoring
    against a stale answer key would report numbers for data we no longer
    produce. "Older" means either a different version or a different
    source fingerprint, because a change to the generator that nobody
    versioned is exactly the one that slips through.
    """
    out = Path("data") / f"seed_{seed}_{difficulty}_{n}"
    if not _is_current(out):
        cfg = GenConfig(
            seed=seed, n_orders=n, days=days, difficulty=difficulty, out_dir=out
        )
        _, key, _ = generate(cfg)
        if key["unplanted_codes"]:
            raise SystemExit(
                f"seed {seed} could not plant: {', '.join(key['unplanted_codes'])}"
            )
    return out


def _is_current(batch: Path) -> bool:
    path = batch / "answer_key.json"
    if not path.exists():
        return False
    try:
        key = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    stamp = key.get("generator", {})
    return (
        stamp.get("version") == GENERATOR_VERSION
        and stamp.get("fingerprint") == source_fingerprint()
    )


def run_eval(
    seeds: tuple[int, ...] = REPORT_SEEDS,
    n: int = 500,
    difficulty: str = "medium",
    days: int = 45,
) -> dict:
    scores = [
        score_batch(
            _batch_for(seed, n, difficulty, days),
            # The record count belongs in the name: without it a
            # 5,000-record run silently overwrote the 500-record one,
            # and the committed exception list was rebuilt from the
            # wrong run.
            out_dir=Path("out") / f"eval_seed_{seed}_{difficulty}_{n}",
        )
        for seed in seeds
    ]

    worst = min(scores, key=lambda s: (s.match_rate, -s.wrong_matches))
    summary = {
        "system": SYSTEM,
        "seeds": list(seeds),
        "size": n,
        "difficulty": difficulty,
        "average_match_rate": round(sum(s.match_rate for s in scores) / len(scores), 2),
        "worst_match_rate": worst.match_rate,
        "worst_seed": worst.seed,
        "wrong_matches_total": sum(s.wrong_matches for s in scores),
        "average_trap_score": round(sum(s.trap_score for s in scores) / len(scores), 2),
        "unknowns_total": sum(len(s.unknowns) for s in scores),
        "learned_labels_total": sum(s.labels for s in scores),
        "wrong_labels_total": sum(len(s.wrong_labels) for s in scores),
        "rejected_total": sum(s.rejected for s in scores),
        "average_records_per_second": round(
            sum(s.records_per_second for s in scores) / len(scores), 1
        ),
        "matches_by_tier": {
            tier: sum(s.by_tier.get(tier, 0) for s in scores)
            for tier in ("tier1", "tier2", "tier3")
        },
        "audit_chains_intact": all(s.audit_chain_intact for s in scores),
    }
    return {"summary": summary, "seeds": [s.to_json() for s in scores]}


def _print(results: dict) -> None:
    summary = results["summary"]
    print(
        f"CloseProof evaluation  system={summary['system']}  "
        f"size={summary['size']}  difficulty={summary['difficulty']}"
    )
    print()
    header = (
        f"{'seed':>5}  {'match rate':>10}  {'wrong':>5}  {'traps':>6}  "
        f"{'unknowns':>8}  {'rejected':>8}  {'rec/s':>7}"
    )
    print(header)
    print("-" * len(header))
    for seed in results["seeds"]:
        print(
            f"{seed['seed']:>5}  {seed['match_rate']:>9.2f}%  "
            f"{seed['wrong_matches']:>5}  {seed['trap_score']:>5.0f}%  "
            f"{seed['unknown_count']:>8}  {seed['rejected']:>8}  "
            f"{seed['records_per_second']:>7.0f}"
        )
    print("-" * len(header))
    print(
        f"{'avg':>5}  {summary['average_match_rate']:>9.2f}%  "
        f"{summary['wrong_matches_total']:>5}  "
        f"{summary['average_trap_score']:>5.0f}%  "
        f"{summary['unknowns_total']:>8}  {summary['rejected_total']:>8}  "
        f"{summary['average_records_per_second']:>7.0f}"
    )
    print(
        f"  worst seed {summary['worst_seed']} at "
        f"{summary['worst_match_rate']:.2f}%"
    )
    if summary.get("learned_labels_total"):
        print(
            f"  learned labels   {summary['learned_labels_total']} credits "
            f"named as income from outside Razorpay, "
            f"{summary.get('wrong_labels_total', 0)} of them wrongly"
        )
    print()

    first = results["seeds"][0]
    print(f"matches by tier   {summary['matches_by_tier']}")
    print()
    print("match rate by link (averaged)")
    for link in first["links"]:
        rates = [s["links"][link]["match_rate"] for s in results["seeds"]]
        wrong = sum(s["links"][link]["wrong"] for s in results["seeds"])
        print(
            f"  {link:<26} {sum(rates) / len(rates):>6.2f}%   wrong matches {wrong}"
        )
    print()

    print("diagnosis by reason code (planted -> named correctly)")
    codes = first["diagnosis"]
    for code in codes:
        planted = sum(s["diagnosis"][code]["planted"] for s in results["seeds"])
        found = sum(s["diagnosis"][code]["diagnosed"] for s in results["seeds"])
        wrongly = sum(s["diagnosis"][code]["wrongly_named"] for s in results["seeds"])
        note = "" if found or not planted else "   (waits for the gap detective)"
        extra = f"   wrongly named {wrongly}" if wrongly else ""
        print(f"  {code:<28} {found:>3} / {planted:<3}{note}{extra}")
    print()

    print(f"honest unknowns, seed {first['seed']}:")
    for unknown in first["unknowns"]:
        print(
            f"  {unknown['exc_id']}  {unknown['status']:<11} "
            f"{unknown['reason_code']:<22} INR {unknown['amount_inr']:>12}  "
            f"{unknown['expected']}"
        )
    if not first["unknowns"]:
        print("  none")


def _write(results: dict) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    summary = results["summary"]
    name = f"{summary['system']}_{summary['difficulty']}_{summary['size']}"
    (RESULTS_DIR / f"{name}.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    lines = [
        f"# Evaluation: {summary['system']}",
        "",
        f"Seeds {summary['seeds']}, {summary['size']} records, "
        f"{summary['difficulty']} difficulty.",
        "",
        "| Seed | Match rate | Wrong matches | Trap score | Honest unknowns | Records/s |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for seed in results["seeds"]:
        lines.append(
            f"| {seed['seed']} | {seed['match_rate']:.2f}% | "
            f"{seed['wrong_matches']} | {seed['trap_score']:.0f}% | "
            f"{seed['unknown_count']} | {seed['records_per_second']:.0f} |"
        )
    lines += [
        f"| **average** | **{summary['average_match_rate']:.2f}%** | "
        f"**{summary['wrong_matches_total']}** | "
        f"**{summary['average_trap_score']:.0f}%** | "
        f"**{summary['unknowns_total']}** | "
        f"**{summary['average_records_per_second']:.0f}** |",
        f"| worst (seed {summary['worst_seed']}) | "
        f"{summary['worst_match_rate']:.2f}% | | | | |",
        "",
        f"Learned labels: {summary.get('learned_labels_total', 0)} credits were "
        f"named as income from outside Razorpay by a learned rule, "
        f"{summary.get('wrong_labels_total', 0)} of them wrongly.",
        "",
        "Wrong matches are certified matches that disagree with the answer key. "
        "The target is zero, and it is the number to read first.",
        "",
    ]
    path = RESULTS_DIR / f"{name}.md"
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.score")
    parser.add_argument("--seeds", type=int, nargs="+", default=list(REPORT_SEEDS))
    parser.add_argument("--n", type=int, default=500)
    parser.add_argument("--days", type=int, default=45)
    parser.add_argument("--difficulty", default="medium")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    results = run_eval(tuple(args.seeds), args.n, args.difficulty, args.days)
    path = _write(results)
    if not args.quiet:
        _print(results)
        print()
        print(f"written to {path} and {path.with_suffix('.json')}")
    summary = results["summary"]
    # A wrong match fails the run, and so does a wrong learned label: both
    # are CloseProof saying something untrue.
    return (
        0
        if summary["wrong_matches_total"] == 0
        and summary.get("wrong_labels_total", 0) == 0
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
