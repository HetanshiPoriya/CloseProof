"""Step 2: plant problems.

A share of settlements is chosen and given `difficulty` problems each.
With `ensure_all_codes` on, every one of the 14 reason codes is placed at
least once, so a run is never silently missing a code.
"""

from __future__ import annotations

import math

from .chaos import REASON_CODES, all_chaos
from .context import GenContext
from .models import Settlement


def _hosts_for(
    ctx: GenContext, chaos, hosts: list[Settlement], used: dict[str, set[str]], k: int
) -> list[Settlement]:
    return [
        h
        for h in hosts
        if len(used[h.settlement_id]) < k
        and chaos.code not in used[h.settlement_id]
        and chaos.applies(ctx, h)
    ]


def plant_all(ctx: GenContext) -> list[str]:
    """Plant the chaos. Returns the codes that could not be placed."""
    cfg = ctx.cfg
    settlements = ctx.settlement_list()
    if not settlements:
        return list(REASON_CODES)

    chaos_by_code = {c.code: c for c in all_chaos()}
    k = cfg.problems_per_broken_settlement

    wanted = round(len(settlements) * cfg.chaos_rate)
    if cfg.ensure_all_codes:
        wanted = max(wanted, math.ceil(len(REASON_CODES) / k))
    n_broken = max(1, min(len(settlements), wanted))

    ids = [s.settlement_id for s in settlements]
    broken_ids = sorted(ctx.rng.sample(ids, n_broken))
    hosts = [ctx.settlements[i] for i in broken_ids]
    used: dict[str, set[str]] = {i: set() for i in broken_ids}

    unplanted: list[str] = []

    # Pass 1: cover every reason code at least once.
    if cfg.ensure_all_codes:
        for code in REASON_CODES:
            chaos = chaos_by_code[code]
            options = _hosts_for(ctx, chaos, hosts, used, k)
            if not options:
                unplanted.append(code)
                continue
            host = ctx.rng.choice(options)
            if _apply(ctx, chaos, host):
                used[host.settlement_id].add(code)
            else:
                unplanted.append(code)

    # Pass 2: fill the remaining room with randomly chosen codes.
    codes = list(REASON_CODES)
    for host in hosts:
        while len(used[host.settlement_id]) < k:
            options = [
                c
                for c in codes
                if c not in used[host.settlement_id]
                and chaos_by_code[c].applies(ctx, host)
            ]
            if not options:
                break
            code = ctx.rng.choice(options)
            if _apply(ctx, chaos_by_code[code], host):
                used[host.settlement_id].add(code)
            else:
                codes_left = [c for c in options if c != code]
                if not codes_left:
                    break
                used[host.settlement_id].add(code)  # do not try it again here

    return unplanted


def _apply(ctx: GenContext, chaos, host: Settlement) -> bool:
    injections = chaos.plant(ctx, host)
    if not injections:
        return False
    for injection in injections:
        ctx.record(injection)
    return True
