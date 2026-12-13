"""Ask the last run a question: python -m qa "why did I get 48,820 on 5 Dec?"

With no question, a few worked examples are answered from whatever the
last run actually contains, which is also what the video shows.
"""

from __future__ import annotations

import argparse
import json

from common.money import rupees
from detective.llm import LLM
from store.db import open_store

from .ask import ask
from .index import Answerable
from .wording import reword


def examples(view: Answerable) -> list[str]:
    """Questions worth asking of this particular run."""
    out: list[str] = []
    for cert in view.certificates():
        if cert["link"] == "settlement->bank_credit":
            out.append(f"Why did I get INR {rupees(int(cert['target_paise']))}?")
            break
    for exc in view.exceptions():
        if exc.get("cert_id"):
            out.append(f"What happened with {exc['cert_id']}?")
            break
    out.append("Why did I get 48,820 on 5 Dec instead of 50,000?")
    return out


def _print(view: Answerable, question: str, llm: LLM | None) -> None:
    answer = ask(view, question)
    print(f"\nQ  {question}")
    print(f"A  [{answer.status}] {answer.text}")
    if answer.cert_ids:
        print(f"   certificates: {', '.join(answer.cert_ids)}")
    for exc in answer.exceptions[:3]:
        print(f"   {exc['exc_id']} {exc['reason_code']}")
    if llm is not None and llm.enabled:
        rewrite = reword(answer, llm)
        if rewrite.used:
            print(f"   in plain words: {rewrite.text}")
        else:
            print(f"   the model's wording was refused: {rewrite.refused_because}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m qa", description="Ask the last run about a settlement"
    )
    parser.add_argument("question", nargs="*", help="the question, in plain English")
    parser.add_argument("--db", default=None, help="database URL")
    parser.add_argument("--json", action="store_true", help="print the answer as JSON")
    args = parser.parse_args(argv)

    store = open_store(args.db)
    view = Answerable(store)
    if not view.certificates():
        print("The fact store is empty: run `python -m run` first.")
        store.close()
        return 1

    llm = LLM.from_env(cache_path=".cache/llm.json")
    questions = [" ".join(args.question)] if args.question else examples(view)

    if args.json:
        payload = [ask(view, q).to_json() for q in questions]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"CloseProof Q&A  {len(view.certificates())} certificates, "
              f"{len(view.exceptions())} exceptions in the store")
        if not llm.enabled:
            print("  (no model configured: answers are the built-in wording)")
        for question in questions:
            _print(view, question, llm)
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
