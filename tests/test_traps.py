"""A trap is a chance to be wrong. It must be a real one."""

from __future__ import annotations

from collections import defaultdict


def _traps_of(key: dict, kind: str) -> list[dict]:
    return [t for t in key["trap_details"] if t["kind"] == kind]


def _net_by_settlement(batch) -> dict[str, int]:
    net: dict[str, int] = defaultdict(int)
    for row in batch.recon:
        if not int(row["on_hold"]):
            net[row["settlement_id"]] += int(row["credit"]) - int(row["debit"])
    return net


def test_traps_are_recorded_in_both_shapes(answer_key):
    assert answer_key["traps"]
    assert len(answer_key["traps"]) == len(answer_key["trap_details"])
    assert answer_key["traps"] == [t["rows"] for t in answer_key["trap_details"]]


def test_twin_payments_really_share_an_amount_and_a_date(batch, answer_key):
    payments = {row["payment_id"]: row for row in batch.payments}
    settled = {
        row["payment_id"]: row["settled_at"]
        for row in batch.recon
        if row["type"] == "payment"
    }
    traps = _traps_of(answer_key, "TWIN_PAYMENT_AMOUNT")
    assert traps
    for trap in traps:
        left, right = trap["rows"]
        assert payments[left]["amount_paise"] == payments[right]["amount_paise"]
        assert settled[left] == settled[right]
        assert left != right


def test_twin_settlement_nets_are_identical(batch, answer_key):
    nets = _net_by_settlement(batch)
    traps = _traps_of(answer_key, "TWIN_SETTLEMENT_NET")
    assert traps
    for trap in traps:
        a, b = trap["rows"][0], trap["rows"][1]
        assert nets[a] == nets[b]


def test_one_paisa_traps_are_exactly_one_paisa_apart(batch, answer_key):
    nets = _net_by_settlement(batch)
    traps = _traps_of(answer_key, "ONE_PAISA_APART")
    assert traps
    for trap in traps:
        a, b = trap["rows"][0], trap["rows"][1]
        assert abs(nets[a] - nets[b]) == 1


def test_colliding_utrs_differ_only_at_the_end(batch, answer_key):
    utrs = {row["settlement_id"]: row["settlement_utr"] for row in batch.recon}
    traps = _traps_of(answer_key, "UTR_PREFIX_COLLISION")
    assert traps
    for trap in traps:
        a, b = trap["rows"]
        left, right = utrs[a], utrs[b]
        assert left != right
        assert len(left) == len(right)
        assert left[:-2] == right[:-2]


def test_no_money_problem_sits_on_a_trap_row(answer_key):
    """A trap must not change how much money is owed, and no planted
    problem may hide behind one: otherwise a system that falls for the
    trap could look right by accident.

    Problems that move no money, such as garbled bank text, are allowed
    to land on the same settlement. That combination is harder, not
    unfair.
    """
    trap_rows = {row for trap in answer_key["trap_details"] for row in trap["rows"]}
    for record in answer_key["bank_credits"].values():
        for item in record["planted"]:
            if item["delta_paise"] == 0:
                continue
            assert not (set(item["rows"]) & trap_rows), item
