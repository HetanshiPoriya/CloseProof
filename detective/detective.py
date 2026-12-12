"""The detective itself: from a gap to a proven reason.

Four steps, and only the third one has any cleverness in it:

  1. **Frame the case.** For one bank credit, what did the shop's books
     expect? That is the orders behind the payments in the batch, less
     the fees and GST deducted. The difference against the credit is the
     gap.
  2. **Gather candidates.** Every leak generator looks at the rows and
     offers exact reasons, each with its paise taken from the data.
  3. **Solve.** The smallest set of candidates that adds up to the gap
     exactly, and only if no other set fits.
  4. **Prove it.** The explanation goes to the verifier as a certificate
     whose terms carry no amounts. If the verifier refuses it, it is not
     an explanation: it is an honest unknown.

The LLM is not in that list. It only rewords the result.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from common.bankcal import BankCalendar
from match.certificate import CertIds, Leftover, Proposal, Term
from match.index import row_effect, terms_for
from store.db import Fact, FactStore

from .case import Candidate, Case, Finding
from .leaks import FINDING_LEAKS, GAP_LEAKS, rounding
from .solver import Explanation, explain
from .view import FactsView
from .wording import action_for, say

LINK_LEDGER_BANK = "ledger->bank_credit"
LINK_SETTLEMENT_BANK = "settlement->bank_credit"

# Leftovers the detective takes over, and the kinds it suppresses once it
# has explained the same money.
TAKES = ("settlement_does_not_balance",)
PAIRABLE = ("bank_credit_unmatched", "settlement_unmatched")
MAX_ROUNDING_PAISE = 1
PAIR_WINDOW_DAYS = 7
SAME_MONEY = {
    "payment_without_order": "ORPHAN_PAYMENT",
    "order_amount_differs": "CAPTURE_DIFFERS_FROM_ORDER",
}


@dataclass
class Diagnosis:
    """One queue row the detective is asking for, before the verifier has
    had its say."""

    status: str                  # DIAGNOSED | AMBIGUOUS | UNEXPLAINED
    reason_code: str
    paise: int
    rows: list[str]
    explanation: str
    suggested_action: str
    cert_id: str | None = None
    link: str | None = None
    case_id: str = ""


@dataclass
class DetectiveResult:
    cases: list[Case] = field(default_factory=list)
    explanations: dict[str, Explanation] = field(default_factory=dict)
    proposals: list[Proposal] = field(default_factory=list)   # diagnoses
    rescues: list[Proposal] = field(default_factory=list)     # rounding matches
    diagnoses: list[Diagnosis] = field(default_factory=list)
    findings: list[Diagnosis] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    @property
    def by_status(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.diagnoses:
            counts[item.status] = counts.get(item.status, 0) + 1
        return dict(sorted(counts.items()))

    def to_json(self) -> dict:
        return {
            "stats": self.stats,
            "cases": [case.to_json() for case in self.cases],
            "explanations": {
                case_id: found.to_json()
                for case_id, found in self.explanations.items()
            },
        }


class Detective:
    def __init__(
        self,
        store: FactStore,
        ids: CertIds | None = None,
        cal: BankCalendar | None = None,
        llm=None,
    ) -> None:
        self._rescues: list[Proposal] = []
        self.facts = FactsView(store, cal or BankCalendar.load())
        self.ids = ids or CertIds("DIAG")
        self.llm = llm
        self.templates: dict[str, str] = {}
        self._claimed: set[tuple[str, str]] = set()
        self._cased_credits: set[str] = set()

    # ------------------------------------------------------------ the work

    def run(
        self,
        matched: list[Proposal],
        leftovers: list[Leftover],
    ) -> DetectiveResult:
        """Explain every credit we can see, matched or not."""
        result = DetectiveResult()
        self.templates = self._wording()
        self._rescues = []

        cases = self._cases(matched, leftovers)
        result.rescues = self._rescues
        for case in cases:
            result.cases.append(case)
            candidates = self._candidates(case)
            found = explain(case, candidates)
            result.explanations[case.case_id] = found
            self._record(result, case, found)
            for finding in self._findings(case):
                result.findings.append(
                    Diagnosis(
                        status="DIAGNOSED",
                        reason_code=finding.code,
                        paise=finding.paise,
                        rows=list(finding.rows),
                        explanation=say(finding, case, self.templates),
                        suggested_action=action_for(finding.code),
                        link=LINK_LEDGER_BANK,
                        case_id=case.case_id,
                    )
                )

        counts: dict[str, int] = {}
        for item in result.diagnoses + result.findings:
            counts[item.reason_code] = counts.get(item.reason_code, 0) + 1
        result.stats = {
            "cases": len(result.cases),
            "explained": sum(
                1 for f in result.explanations.values() if f.status == "EXPLAINED"
            ),
            "ambiguous": sum(
                1 for f in result.explanations.values() if f.status == "AMBIGUOUS"
            ),
            "unexplained": sum(
                1 for f in result.explanations.values() if f.status == "UNEXPLAINED"
            ),
            "diagnoses": len(result.diagnoses),
            "findings": len(result.findings),
            "rescues": len(result.rescues),
            "by_reason": dict(sorted(counts.items())),
            "llm": {
                "provider": getattr(self.llm, "provider", "none"),
                "templates_used": sorted(self.templates),
                "uses": [use.to_json() for use in getattr(self.llm, "uses", [])],
            },
        }
        return result

    def suppressed(
        self, leftovers: list[Leftover], rescued: list[Proposal] | None = None
    ) -> list[Leftover]:
        """The leftovers still worth reporting after the detective has run.

        A case the detective took over, money it has already named, and a
        credit the verifier has since certified must not be reported
        twice in the same queue.
        """
        closed: set[str] = set()
        for proposal in rescued or []:
            closed.add(proposal.target_fact)
            closed.add(proposal.left_fact)

        keep: list[Leftover] = []
        for left in leftovers:
            if left.kind in PAIRABLE and any(row in closed for row in left.rows):
                continue
            if left.kind in TAKES and any(
                row in self._cased_credits for row in left.rows
            ):
                continue
            code = SAME_MONEY.get(left.kind)
            if code and any(
                (code, key) in self._claimed for key in self._keys(left.rows)
            ):
                continue
            keep.append(left)
        return keep

    # --------------------------------------------------------- step 1: cases

    def _cases(
        self, matched: list[Proposal], leftovers: list[Leftover]
    ) -> list[Case]:
        cases: list[Case] = []
        seen: set[str] = set()

        for proposal in matched:
            if proposal.link != LINK_SETTLEMENT_BANK:
                continue
            credit = self.facts.facts.get(proposal.target_fact)
            if credit is None or credit.fact_id in seen:
                continue
            rows = self._batch_rows(term.fact_id for term in proposal.terms)
            case = self._case(credit, rows, note=f"matched by {proposal.tier}")
            if case is not None:
                seen.add(credit.fact_id)
                cases.append(case)

        for credit, rows, residual in self._pairs(leftovers):
            if credit.fact_id in seen:
                continue
            case = self._case(
                credit,
                rows,
                note=(
                    f"paired with the only settlement whose net is within "
                    f"{abs(residual)} paisa of it"
                ),
            )
            if case is None:
                continue
            seen.add(credit.fact_id)
            cases.append(case)
            self._rescue(case, rows, residual, "a rounding difference")

        for left in leftovers:
            if left.kind not in TAKES:
                continue
            credit_id = next(
                (row for row in left.rows if row.startswith("bank:")), None
            )
            credit = self.facts.facts.get(credit_id) if credit_id else None
            if credit is None or credit.fact_id in seen:
                continue
            rows = self._batch_rows(left.rows)
            case = self._case(credit, rows, note=left.note)
            if case is not None:
                seen.add(credit.fact_id)
                cases.append(case)
                self._rescue(
                    case,
                    [row for row in case.rows if not self.facts.is_held(row)],
                    -left.gap_paise,
                    left.note,
                )

        self._cased_credits = seen
        return cases

    def _batch_rows(self, fact_ids) -> list[Fact]:
        """Every row of the batch these facts belong to.

        A certificate proves the credit from the rows that paid it, and a
        held row pays nothing - so it is not in the certificate. It is
        still part of the batch, and it is exactly why the batch is short
        of what the shop's books expected, so the case needs it.
        """
        rows = self._recon_rows(fact_ids)
        settlements = {
            str(row.key("settlement_id")) for row in rows if row.key("settlement_id")
        }
        for settlement_id in settlements:
            rows.extend(self.facts.rows_by_settlement.get(settlement_id, []))
        seen: dict[str, Fact] = {row.fact_id: row for row in rows}
        return [seen[key] for key in sorted(seen)]

    def _recon_rows(self, fact_ids) -> list[Fact]:
        rows: dict[str, Fact] = {}
        for fact_id in fact_ids:
            fact = self.facts.facts.get(fact_id)
            if fact is None or fact.source != "recon":
                continue
            rows[fact.fact_id] = fact
        return [rows[key] for key in sorted(rows)]

    def _case(self, credit: Fact, rows: list[Fact], note: str) -> Case | None:
        """What the books expected for this credit, and the terms that say so.

        Every settled line gives up its fee and GST; every line with an
        order behind it brings that order's amount, which is what the
        shop's books expect to receive.
        """
        if not rows:
            return None
        terms: list[tuple[str, str, int]] = []
        expected = 0
        for row in rows:
            if row.kind != "recon_payment" or self.facts.is_held(row):
                # Held money is not due in this batch, and the batch that
                # pays it out is the one that names its order.
                continue
            terms.append((row.fact_id, "fee", -1))
            terms.append((row.fact_id, "tax", -1))
            expected -= row.field("fee") + row.field("tax")
            order = self.facts.order_of(row)
            if order is not None:
                terms.append((order.fact_id, "amount", 1))
                expected += order.field("amount")
        if not terms:
            return None
        settlements = sorted(
            {str(row.key("settlement_id")) for row in rows if row.key("settlement_id")}
        )
        return Case(
            case_id=f"CASE-{credit.fact_id.split(':', 1)[-1]}",
            settlement_id=settlements[0] if len(settlements) == 1 else None,
            credit_fact=credit.fact_id,
            credit_paise=credit.field("amount"),
            expected_paise=expected,
            baseline_terms=terms,
            rows=rows,
            note=note,
        )

    # ---------------------------------------------------- step 2: candidates

    def _candidates(self, case: Case) -> list[Candidate]:
        out: list[Candidate] = []
        for leak in GAP_LEAKS:
            out.extend(leak.generate(case, self.facts))
        return _deduped(out)

    def _findings(self, case: Case) -> list[Finding]:
        out: list[Finding] = []
        for leak in FINDING_LEAKS:
            out.extend(leak.findings(case, self.facts))
        return out

    # ------------------------------------------------- steps 3 and 4: output

    def _record(
        self, result: DetectiveResult, case: Case, found: Explanation
    ) -> None:
        if found.status == "EXPLAINED":
            if not found.chosen:
                return                     # the batch balances: nothing to say
            proposal = self._proposal(case, found)
            result.proposals.append(proposal)
            for reason in found.chosen:
                result.diagnoses.append(
                    Diagnosis(
                        status="DIAGNOSED",
                        reason_code=reason.code,
                        paise=reason.paise,
                        rows=list(reason.rows),
                        explanation=say(reason, case, self.templates),
                        suggested_action=action_for(reason.code),
                        cert_id=proposal.cert_id,
                        link=LINK_LEDGER_BANK,
                        case_id=case.case_id,
                    )
                )
                for row in reason.rows:
                    for key in self._keys([row]):
                        self._claimed.add((reason.code, key))
            return

        if found.status == "AMBIGUOUS":
            groups = [found.chosen] + found.others
            names = " or ".join(
                ", ".join(sorted({c.code for c in group})) for group in groups
            )
            result.diagnoses.append(
                Diagnosis(
                    status="AMBIGUOUS",
                    reason_code="AMBIGUOUS",
                    paise=case.gap_paise,
                    rows=[case.credit_fact] if case.credit_fact else [],
                    explanation=(
                        f"{case.settlement_id or case.case_id} is off by "
                        f"{case.gap_paise} paise and more than one explanation "
                        f"fits exactly: {names}. CloseProof will not guess."
                    ),
                    suggested_action=action_for("AMBIGUOUS"),
                    link=LINK_LEDGER_BANK,
                    case_id=case.case_id,
                )
            )
            return

        result.diagnoses.append(
            Diagnosis(
                status="UNEXPLAINED",
                reason_code="UNEXPLAINED",
                paise=case.gap_paise,
                rows=[case.credit_fact] if case.credit_fact else [],
                explanation=(
                    f"{case.settlement_id or case.case_id} is off by "
                    f"{case.gap_paise} paise: {found.why}"
                ),
                suggested_action=action_for("UNEXPLAINED"),
                link=LINK_LEDGER_BANK,
                case_id=case.case_id,
            )
        )

    def _proposal(self, case: Case, found: Explanation) -> Proposal:
        terms = [Term(*term) for term in case.baseline_terms]
        for reason in found.chosen:
            terms.extend(Term(*term) for term in reason.terms)
        codes = ", ".join(sorted({reason.code for reason in found.chosen}))
        return Proposal(
            cert_id=self.ids.next(),
            claim=(
                f"the gap between the shop's books and bank credit "
                f"{case.credit_fact} is explained by {codes}"
            ),
            link=LINK_LEDGER_BANK,
            target_fact=case.credit_fact or "",
            terms=terms,
            proposed_by="detective",
            tier="detective",
            left_fact=f"ledger:{case.settlement_id or case.case_id}",
            right_fact=case.credit_fact or "",
            reasons=[reason.to_reason() for reason in found.chosen],
            residual_paise=found.residual_paise,
            detail=found.why,
        )

    def _pairs(self, leftovers: list[Leftover]):
        """An unmatched credit and an unmatched settlement a paisa apart.

        Nothing in the files links these two - the bank text lost the
        reference and the amount is not exact, so neither keys nor rules
        could do it. One thing is still true: of everything left over,
        exactly one settlement is within a paisa of this credit and this
        credit is the only one within a paisa of that settlement. That
        two-way uniqueness is the same test Tier 3 uses, and without it
        this would be a guess, so a pair that fails it is left alone.
        """
        credits = [
            fact
            for left in leftovers
            if left.kind == "bank_credit_unmatched"
            for fact in [self.facts.facts.get(left.rows[0])]
            if fact is not None
        ]
        groups: list[tuple[str, list[Fact], int]] = []
        for left in leftovers:
            if left.kind != "settlement_unmatched":
                continue
            settlement_id = left.rows[0].split(":", 1)[-1]
            rows = [
                row
                for row in self.facts.rows_by_settlement.get(settlement_id, [])
                if not self.facts.is_held(row)
            ]
            if rows:
                groups.append(
                    (settlement_id, rows, sum(row_effect(row) for row in rows))
                )

        near: list[tuple[Fact, str, list[Fact], int]] = []
        for credit in credits:
            for settlement_id, rows, expected in groups:
                residual = credit.field("amount") - expected
                if abs(residual) > MAX_ROUNDING_PAISE:
                    continue
                when = [row.occurred_on for row in rows if row.occurred_on]
                if (
                    when
                    and credit.occurred_on
                    and abs((credit.occurred_on - max(when)).days) > PAIR_WINDOW_DAYS
                ):
                    continue
                near.append((credit, settlement_id, rows, residual))

        for credit, settlement_id, rows, residual in near:
            if sum(1 for other in near if other[0] is credit) != 1:
                continue
            if sum(1 for other in near if other[1] == settlement_id) != 1:
                continue
            yield credit, rows, residual

    def _rescue(
        self, case: Case, rows: list[Fact], residual: int, note: str
    ) -> None:
        """A settlement a paisa away from its credit is still that credit.

        The match is proposed with the paisa declared as a rounding
        residual, which is the only residual the verifier allows, so the
        credit is matched and the paisa is still reported.
        """
        if rounding.candidate_for(case, residual) is None:
            return
        terms: list[Term] = []
        for row in rows:
            terms.extend(terms_for(row))
        if not terms:
            return
        self._rescues.append(
            Proposal(
                cert_id=self.ids.next(),
                claim=(
                    f"bank credit {case.credit_fact} is settlement "
                    f"{case.settlement_id}, to a rounding difference of "
                    f"{abs(residual)} paisa"
                ),
                link=LINK_SETTLEMENT_BANK,
                target_fact=case.credit_fact or "",
                terms=terms,
                proposed_by="detective",
                tier="detective",
                left_fact=f"settlement:{case.settlement_id}",
                right_fact=case.credit_fact or "",
                reasons=[
                    {
                        "code": rounding.code,
                        "rows": [case.credit_fact],
                        "paise": abs(residual),
                    }
                ],
                residual_paise=residual,
                detail=note,
            )
        )

    # ------------------------------------------------------------ internals

    def _wording(self) -> dict[str, str]:
        if self.llm is None or not getattr(self.llm, "enabled", False):
            return {}
        return self.llm.templates()

    def _keys(self, fact_ids: list[str]) -> set[str]:
        """The business keys a set of facts stands for, so two reports of
        the same money can be recognised as the same money."""
        out: set[str] = set()
        for fact_id in fact_ids:
            fact = self.facts.facts.get(fact_id)
            if fact is None:
                continue
            for name in ("payment_id", "order_id", "entity_id"):
                value = fact.key(name)
                if value:
                    out.add(f"{name}={value}")
        return out


def _deduped(candidates: list[Candidate]) -> list[Candidate]:
    """Two candidates with the same code and the same terms are one
    candidate. Two with the same terms and different codes are not: that
    is a real ambiguity, and the solver will say so."""
    seen: set[tuple] = set()
    out: list[Candidate] = []
    for candidate in candidates:
        key = (candidate.code, tuple(sorted(candidate.terms)))
        if key in seen:
            continue
        seen.add(key)
        out.append(candidate)
    return out
