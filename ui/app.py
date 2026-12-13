"""The dashboard: streamlit run ui/app.py

Nothing on these screens is computed here. The numbers come from the
run's own report, the certificates come from the store, and the Q&A
comes from qa/, so what a judge sees on screen is what `make run` wrote
and what `make eval` scores.
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# `streamlit run ui/app.py` runs this file as a script, so the repo root
# is not on the path and `import store` would fail. Put it there first.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.money import rupees
from detective.llm import LLM
from learn.ledger import Ledger
from qa.ask import ask
from qa.index import Answerable
from qa.wording import reword
from store.db import open_store

from ui.format import (
    OPEN,
    SCREENS,
    audit_rows,
    balances,
    by_reason,
    exception_rows,
    headline,
    rule_rows,
    term_rows,
)

TITLE = "CloseProof"
TAGLINE = "Reconciliation that proves every match, and says I do not know when it cannot."


@st.cache_resource
def _store():
    return open_store()


def _view() -> Answerable:
    return Answerable(_store())


def _report() -> dict:
    runs = _store().runs()
    return runs[-1] if runs else {}


# ----------------------------------------------------------------- screens


def overview(view: Answerable) -> None:
    report = _report()
    if not report:
        st.warning("No run has finished against this store yet. Run `make run` first.")
        return

    st.caption(
        f"Run {report.get('run_id')} on {report.get('batch_dir')}, "
        f"finished {report.get('finished_at')}"
    )
    columns = st.columns(4)
    for column, (label, value, meaning) in zip(columns, headline(report)):
        column.metric(label, value)
        column.caption(meaning)

    totals = report.get("totals") or {}
    if int(totals.get("rejected", 0)) == 0:
        st.success(
            "The verifier refused nothing in this run: every proposed match "
            "was re-checked from the rows and passed."
        )
    else:
        st.info(
            f"The verifier refused {totals['rejected']} proposal(s). A refused "
            "match is reported as an exception, never as a match."
        )

    if _store().audit_chain_is_intact():
        st.success("The audit chain is intact: no entry has been edited since it was written.")
    else:
        st.error("The audit chain is BROKEN: an entry was edited after it was written.")

    left, right = st.columns(2)
    with left:
        st.subheader("Matches by tier")
        st.dataframe(
            [
                {"Tier": tier, "Matches": count}
                for tier, count in (totals.get("matches_by_tier") or {}).items()
            ],
            hide_index=True,
            use_container_width=True,
        )
    with right:
        st.subheader("Matches by link")
        st.dataframe(
            [
                {"Link": link, "Matches": count}
                for link, count in (totals.get("matches_by_link") or {}).items()
            ],
            hide_index=True,
            use_container_width=True,
        )

    st.subheader("Exceptions by reason")
    st.dataframe(
        [
            {k: v for k, v in row.items() if k != "paise"}
            for row in by_reason(view.exceptions())
        ],
        hide_index=True,
        use_container_width=True,
    )

    unknowns = [e for e in view.exceptions() if e["status"] in OPEN]
    st.subheader(f"Honest unknowns ({len(unknowns)})")
    st.caption(
        "What this run could not prove. It is on the screen rather than "
        "hidden because a reconciliation that hides these is not finished."
    )
    st.dataframe(
        [
            {k: v for k, v in row.items() if k != "paise"}
            for row in exception_rows(unknowns)
        ],
        hide_index=True,
        use_container_width=True,
    )


def queue(view: Answerable) -> None:
    st.subheader("Exception queue")
    exceptions = view.exceptions()
    if not exceptions:
        st.info("This run left no exceptions.")
        return

    codes = sorted({e["reason_code"] for e in exceptions})
    statuses = sorted({e["status"] for e in exceptions})
    left, middle, right = st.columns(3)
    pick_codes = left.multiselect("Reason", codes, default=[])
    pick_status = middle.multiselect("Status", statuses, default=[])
    least = right.number_input("At least (INR)", min_value=0, value=0, step=100)

    chosen = [
        e
        for e in exceptions
        if (not pick_codes or e["reason_code"] in pick_codes)
        and (not pick_status or e["status"] in pick_status)
        and abs(int(e["paise"])) >= least * 100
    ]
    st.caption(f"{len(chosen)} of {len(exceptions)} exceptions")
    st.dataframe(
        [{k: v for k, v in row.items() if k != "paise"} for row in exception_rows(chosen)],
        hide_index=True,
        use_container_width=True,
    )
    st.download_button(
        "Download this list as CSV",
        _csv(exception_rows(chosen)),
        file_name="exceptions.csv",
        mime="text/csv",
    )


def certificate(view: Answerable) -> None:
    st.subheader("Certificate")
    st.caption(
        "Every term points at one row of one file. The amounts below were "
        "read from those rows, not from the certificate, which carries none."
    )
    certs = view.certificates()
    if not certs:
        st.info("This store holds no certificates yet.")
        return

    ids = [c["cert_id"] for c in certs]
    picked = st.selectbox("Certificate", ids, index=0)
    cert = view.certificate(picked)
    if cert is None:
        st.error(f"No certificate {picked} in this store.")
        return

    st.markdown(f"**{cert['claim']}**")
    st.caption(
        f"{cert['cert_id']} · {cert['tier']} · proposed by {cert['proposed_by']} · "
        f"date window {cert['date_window_days']} day(s) · {cert['verdict']}"
    )
    if cert.get("detail"):
        st.caption(cert["detail"])

    lines = view.lines(cert)
    residual = int(cert.get("residual_paise", 0) or 0)
    target = int(cert["target_paise"])
    st.dataframe(
        [{k: v for k, v in row.items() if k != "paise"} for row in term_rows(lines, target, residual)],
        hide_index=True,
        use_container_width=True,
    )
    if balances(lines, target, residual):
        st.success(
            f"The terms add up to INR {rupees(target)} exactly"
            + (f", with {abs(residual)} paise declared as rounding." if residual else ".")
        )
    else:
        st.error("These terms do not add up to the target. This match was refused.")

    if cert.get("reasons"):
        st.subheader("Reasons cited")
        for reason in cert["reasons"]:
            st.write(f"- `{reason.get('code')}` {reason.get('detail', '')}")

    rows = {cert["target_fact"]} | {t["fact_id"] for t in cert["terms"]}
    related = view.exceptions_for_cert(cert["cert_id"]) or view.exceptions_for_rows(rows)
    if related:
        st.subheader("Exceptions on these rows")
        st.dataframe(
            [{k: v for k, v in r.items() if k != "paise"} for r in exception_rows(related)],
            hide_index=True,
            use_container_width=True,
        )

    with st.expander("The rows behind this certificate"):
        for line in lines:
            fact = view.fact(line.fact_id)
            if fact is None:
                st.write(f"- {line.fact_id}: this row is not in the store")
                continue
            st.write(
                f"- `{line.fact_id}` {fact.file} line {fact.row_no}, "
                f"{line.field} = INR {rupees(line.paise)}, row hash "
                f"`{fact.row_hash[:16]}`"
            )


def rules(view: Answerable) -> None:
    st.subheader("Rules CloseProof learned for itself")
    st.caption(
        "A rule is proposed from what past batches contained, backtested with "
        "the verifier as the only judge, and kept in shadow for three clean "
        "runs before it may publish a match."
    )
    ledger = Ledger.load()
    entries = [ledger.entries[key] for key in sorted(ledger.entries)]
    if not entries:
        st.info("No rules have been proposed yet. Run `make learn`.")
        return

    st.dataframe(rule_rows(entries), hide_index=True, use_container_width=True)
    for entry in entries:
        with st.expander(f"{entry.rule_id}: what the backtests found"):
            st.json(entry.body)
            st.dataframe(entry.shadow_runs, hide_index=True, use_container_width=True)

    st.subheader("Audit log")
    st.caption(
        "Each entry carries the hash of the one before it. Edit an old entry "
        "and the chain breaks."
    )
    st.dataframe(audit_rows(_store().audit_entries()), hide_index=True, use_container_width=True)


def chat(view: Answerable) -> None:
    st.subheader("Ask about a settlement")
    st.caption(
        "Answers come from certificates only. A question no certificate "
        "covers is told so, rather than answered."
    )
    llm = LLM.from_env(cache_path=".cache/llm.json")
    use_model = False
    if llm.enabled:
        use_model = st.checkbox(
            f"Let {llm.model} reword the answer (it may not change any amount)",
            value=False,
        )
    else:
        st.caption("No model is configured, so answers are the built-in wording.")

    question = st.text_input(
        "Question",
        placeholder="Why did I get 48,820 on 5 Dec instead of 50,000?",
    )
    if not question:
        return

    answer = ask(view, question)
    if answer.answered:
        st.success(answer.text)
    elif answer.status == "NO_CERTIFICATE":
        st.warning(answer.text)
    else:
        st.info(answer.text)

    if use_model:
        rewrite = reword(answer, llm)
        if rewrite.used:
            st.markdown(f"**In plain words:** {rewrite.text}")
        else:
            st.error(f"The model's wording was refused: {rewrite.refused_because}")

    for cert_id in answer.cert_ids:
        st.caption(f"Standing on {cert_id}")
    if answer.lines:
        st.dataframe(
            [line.to_json() for line in answer.lines],
            hide_index=True,
            use_container_width=True,
        )
    if answer.exceptions:
        st.dataframe(
            [{k: v for k, v in r.items() if k != "paise"} for r in exception_rows(answer.exceptions)],
            hide_index=True,
            use_container_width=True,
        )


# ------------------------------------------------------------------- shell


def _csv(rows: list[dict]) -> str:
    if not rows:
        return ""
    columns = [k for k in rows[0] if k != "paise"]
    lines = [",".join(columns)]
    for row in rows:
        lines.append(
            ",".join('"' + str(row.get(c, "")).replace('"', '""') + '"' for c in columns)
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    st.set_page_config(page_title=TITLE, layout="wide")
    st.title(TITLE)
    st.caption(TAGLINE)
    view = _view()
    screen = st.sidebar.radio("Screen", SCREENS, index=0)
    st.sidebar.caption(
        f"{len(view.certificates()):,} certificates and "
        f"{len(view.exceptions()):,} exceptions in the store"
    )
    {
        "Overview": overview,
        "Exception queue": queue,
        "Certificate": certificate,
        "Rules": rules,
        "Q&A": chat,
    }[screen](view)


main()
