"""Best-slip construction: one leg per game, at most one promo leg.

Slip EV never falls when a leg's worth (win probability x pick multiplier; on a fixed table, just the probability)
rises, so the best N-leg slip is the top N of the per-game best legs. That holds for Sleeper's Flex too: what it pays
on average is a sum of products of its legs' worths. The one exception is a slip whose payout passes the platform's
cap, which a slip of shorter shots may beat.

A Flex on a base table (Underdog) is different: a miss still pays, by the multipliers of the picks that hit, so how a
leg's worth splits into probability and multiplier matters. It matters too wherever picks pay their own multipliers under
a boost or a bonus entry, which count a slip's profit (of two legs worth the same, the longer shot is better), or past a
payout cap (the likelier leg is). There slips are improved a leg at a time from several starts. That finds the best
there is, or very nearly, on every board tried against brute force; past the cap it can fall a little short.

Promo legs are handled by also trying each promo leg alongside the best non-promo legs from other games.
"""

import math

from .models import Leg, Slip
from .payouts import BaseTable, FixedTable, PerPick

MISS_WEIGHTS = (0.0, 0.1, 0.2, 0.3, 0.45, 0.6)  # where the search starts: how much a miss counts
CAPPED_WEIGHTS = (-0.1, -0.2, -0.35, -0.5, -0.8, -1.2)  # and where a payout cap bites, which favours likelier legs


def _best_per_game(legs: list[Leg], exclude_game: str | None = None) -> list[Leg]:
    best: dict[str, Leg] = {}
    for leg in legs:
        if leg.game_id == exclude_game:
            continue
        if leg.game_id not in best or leg.worth > best[leg.game_id].worth:
            best[leg.game_id] = leg
    return sorted(best.values(), key=lambda l: l.worth, reverse=True)


def _worth_considering(legs: list[Leg]) -> dict[str, list[Leg]]:
    """{game: its legs that no other in the game matches on both win probability and multiplier}."""
    by_game: dict[str, list[Leg]] = {}
    for leg in sorted(legs, key=lambda l: (l.prob, l.multiplier), reverse=True):
        kept = by_game.setdefault(leg.game_id, [])
        if not kept or leg.multiplier > kept[-1].multiplier:
            kept.append(leg)
    return by_game


def _search(legs: list[Leg], model: PerPick | BaseTable, slip_type: str, size: int, bonus: bool, boost: float | None,
            promo: Leg | None = None, capped: bool = False) -> list[Leg]:
    """The best slip of this size that swapping legs finds, one leg per game, around `promo` when given. Each start is
    the top of the per-game best legs under one weight for a miss (what it's worth that a leg is likelier to miss at
    the same worth); each leg in turn is then swapped for the best there is until none improves the slip."""
    by_game = _worth_considering([l for l in legs if promo is None or l.game_id != promo.game_id])
    free = size - (promo is not None)
    if len(by_game) < free:
        return []
    pool = [l for g in by_game.values() for l in g]
    fixed = [(promo.prob, promo.multiplier)] if promo else []

    best, best_back = [], -math.inf
    for weight in (*MISS_WEIGHTS, *(CAPPED_WEIGHTS if capped else ())):
        def score(leg: Leg) -> float:
            return leg.worth / model.EVEN + weight * (1 - leg.prob)

        chosen = sorted((max(g, key=score) for g in by_game.values()), key=score, reverse=True)[:free]
        now, improved = -math.inf, True
        while improved:
            improved = False
            for i in range(free):
                others = chosen[:i] + chosen[i + 1:]
                back = model.beside(slip_type, fixed + [(l.prob, l.multiplier) for l in others], bonus, boost,
                                    promo is not None)
                games = {l.game_id for l in others}
                swap = max((l for l in pool if l.game_id not in games), key=lambda l: back(l.prob, l.multiplier))
                if (found := back(swap.prob, swap.multiplier)) > now + 1e-12:
                    chosen, now, improved = [*chosen[:i], swap, *chosen[i + 1:]], found, True
        if now > best_back:
            best, best_back = chosen, now
    return ([promo] if promo else []) + sorted(best, key=lambda l: l.worth, reverse=True)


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

    # Ranking by worth isn't enough where a miss still pays by the hits, nor under a promo, which counts profit only, nor
    # when the payout cap bites, which makes a long shot worth less.
    capped = any(len(c) == size and model.cap(slip_type, [l.multiplier for l in c], any(l.promo for l in c)) is not None
                 for c in candidates)
    if not isinstance(model, FixedTable) and (
            capped or bonus or boost is not None or (isinstance(model, BaseTable) and slip_type == "flex")):
        for promo in (None, *(l for l in legs if l.promo)):
            candidates.append(_search(regular, model, slip_type, size, bonus, boost, promo, capped))

    best = None
    for chosen in candidates:
        if len(chosen) < size:
            continue
        ev, pct = model.ev([(l.prob, l.multiplier) for l in chosen], slip_type, stake, bonus=bonus, boost=boost,
                           promo_pick=any(l.promo for l in chosen))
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
    different (undocumented, player-unfavourable) structure, and what the
    others do isn't known.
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
