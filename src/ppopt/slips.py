"""Best-slip construction: one leg per game, at most one promo leg.

Slip EV never falls when a leg's worth (win probability x pick multiplier; on a fixed table, just the probability)
rises, so the best N-leg slip is the top N of the per-game best legs. That holds for Sleeper's Flex too: what it pays
on average is a sum of products of its legs' worths. The one exception is a slip whose payout passes the platform's
cap: its EV counts the cap, but a slip of shorter shots may beat it.

A Flex on a base table (Underdog) is different: a miss still pays, by the multipliers of the picks that hit, so how a
leg's worth splits into probability and multiplier matters. There slips are improved a leg at a time from
several starts, which finds the best there is on every board tried against brute force. Promo legs are handled by also trying each promo
leg alongside the best non-promo legs from other games.
"""

import math

from .models import Leg, Slip
from .payouts import BaseTable, FixedTable, PerPick

MISS_WEIGHTS = (0.0, 0.1, 0.2, 0.3, 0.45, 0.6)  # where a base table's Flex search starts: how much a miss counts


def _best_per_game(legs: list[Leg], exclude_game: str | None = None) -> list[Leg]:
    best: dict[str, Leg] = {}
    for leg in legs:
        if leg.game_id == exclude_game:
            continue
        if leg.game_id not in best or leg.worth > best[leg.game_id].worth:
            best[leg.game_id] = leg
    return sorted(best.values(), key=lambda l: l.worth, reverse=True)


def _search(legs: list[Leg], model: BaseTable, slip_type: str, size: int) -> list[Leg]:
    """The best slip of this size that swapping legs finds, one leg per game. With the others fixed, a leg counts by
    hit x worth + miss x (1 - p), so each start is the top of the per-game best legs under one weight for a miss, and
    each leg in turn is swapped for the best there is until none improves the slip."""
    by_game: dict[str, list[Leg]] = {}
    for leg in legs:
        by_game.setdefault(leg.game_id, []).append(leg)
    if len(by_game) < size:
        return []

    def picks(chosen):
        return [(l.prob, l.multiplier) for l in chosen]

    best, best_ev = [], -math.inf
    for weight in MISS_WEIGHTS:
        def score(leg: Leg, hit: float = 1.0, miss: float = weight) -> float:
            return hit * leg.worth + miss * (1 - leg.prob)

        chosen = sorted((max(g, key=score) for g in by_game.values()), key=score, reverse=True)[:size]
        ev, improved = model.ev(picks(chosen), slip_type, 1)[1], True
        while improved:
            improved = False
            for i in range(size):
                others = chosen[:i] + chosen[i + 1:]
                hit, miss = model.slopes(slip_type, picks(others))
                games = {l.game_id for l in others}
                swap = max((l for l in legs if l.game_id not in games), key=lambda l: score(l, hit, miss))
                swapped = [*others, swap]
                if (now := model.ev(picks(swapped), slip_type, 1)[1]) > ev + 1e-12:
                    chosen, ev, improved = [*chosen[:i], swap, *chosen[i + 1:]], now, True
        if ev > best_ev:
            best, best_ev = chosen, ev
    return sorted(best, key=lambda l: l.worth, reverse=True)


def best_slip(
    legs: list[Leg],
    model: FixedTable | PerPick | BaseTable,
    slip_type: str,
    size: int,
    stake: float,
    bonus: bool = False,
    boost: float | None = None,
) -> Slip | None:
    """Highest-EV slip of this type and size under the payout model, or None if too few games."""
    regular = [l for l in legs if not l.promo]

    candidates = [_best_per_game(regular)[:size]]
    for promo in (l for l in legs if l.promo):
        candidates.append([promo] + _best_per_game(regular, exclude_game=promo.game_id)[: size - 1])

    if isinstance(model, BaseTable) and slip_type == "flex":
        candidates.append(_search(regular, model, slip_type, size))

    best = None
    for chosen in candidates:
        if len(chosen) < size:
            continue
        ev, pct = model.ev([(l.prob, l.multiplier) for l in chosen], slip_type, stake, bonus=bonus, boost=boost)
        if best is None or ev > best.ev:
            best = Slip(slip_type, tuple(chosen), ev, pct)
    return best


def best_slips(
    legs: list[Leg],
    model: FixedTable | PerPick | BaseTable,
    stake: float,
    bonus: bool = False,
    boost: float | None = None,
    types: list[str] | None = None,
    sizes: list[int] | None = None,
) -> list[Slip]:
    """Best slip for every type/size the payout model offers, sorted by EV.

    Bonus entries are Power-only: PrizePicks pays bonus Flex lineups on a
    different (undocumented, player-unfavourable) structure.
    """
    slips = []
    for slip_type, by_size in model.table.items():
        if types and slip_type not in types:
            continue
        if bonus and slip_type == "flex":
            continue
        for size in by_size:
            if sizes and size not in sizes:
                continue
            slip = best_slip(legs, model, slip_type, size, stake, bonus=bonus, boost=boost)
            if slip:
                slips.append(slip)
    return sorted(slips, key=lambda s: s.ev, reverse=True)
