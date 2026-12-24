"""Best-slip construction: one leg per game, at most one promo leg.

Slip EV never falls when a leg's worth (win probability x pick multiplier; on a fixed table, just the probability)
rises, so the best N-leg slip is the top N of the per-game best legs. That holds for Sleeper's Flex too: what it pays
on average is a sum of products of its legs' worths. The one exception is a slip whose payout passes the platform's
cap: its EV counts the cap, but a slip of shorter shots may beat it.

A Flex on a base table (Underdog) is different: a miss still pays, by the multipliers of the picks that hit, so how a
leg's worth splits into probability and multiplier matters. There the top legs by worth are a shortlist, and every slip
they make is tried: within 0.01 of the stake of the best there is. Promo legs are handled by also trying each promo
leg alongside the best non-promo legs from other games.
"""

from .models import Leg, Slip
from .payouts import BaseTable, FixedTable, PerPick, add_pick

SHORTLIST = 18  # legs a base table's Flex is searched over


def _best_per_game(legs: list[Leg], exclude_game: str | None = None) -> list[Leg]:
    best: dict[str, Leg] = {}
    for leg in legs:
        if leg.game_id == exclude_game:
            continue
        if leg.game_id not in best or leg.worth > best[leg.game_id].worth:
            best[leg.game_id] = leg
    return sorted(best.values(), key=lambda l: l.worth, reverse=True)


def _search(legs: list[Leg], model: BaseTable, slip_type: str, sizes: list[int]) -> dict[int, list[Leg]]:
    """{size: the best slip of that size the shortlist makes}, one leg per game. The shortlist is the legs worth most,
    and enough games' best legs to fill the largest size."""
    ranked = sorted(legs, key=lambda l: l.worth, reverse=True)
    shortlist = ranked[:SHORTLIST]
    shortlist += [l for l in _best_per_game(legs)[:max(sizes)] if not any(l is s for s in shortlist)]
    best: dict[int, tuple[float, list[Leg]]] = {}

    def extend(start: int, chosen: list[Leg], sums: list[float]):
        size = len(chosen)
        if size in sizes:
            back = model.back(slip_type, sums)
            if size not in best or back > best[size][0]:
                best[size] = (back, chosen)
        if size == max(sizes):
            return
        games = {l.game_id for l in chosen}
        for i in range(start, len(shortlist)):
            if (leg := shortlist[i]).game_id not in games:
                extend(i + 1, [*chosen, leg], add_pick(sums, leg.prob, leg.multiplier))

    extend(0, [], [1.0])
    return {size: chosen for size, (_, chosen) in best.items()}


def _searched(legs, model, slip_type: str, sizes: list[int]) -> dict[int, list[Leg]]:
    """What the search finds, where ranking legs by worth isn't enough."""
    if not (isinstance(model, BaseTable) and slip_type == "flex" and sizes):
        return {}
    return _search([l for l in legs if not l.promo], model, slip_type, sizes)


def best_slip(
    legs: list[Leg],
    model: FixedTable | PerPick | BaseTable,
    slip_type: str,
    size: int,
    stake: float,
    bonus: bool = False,
    boost: float | None = None,
    searched: dict[int, list[Leg]] | None = None,
) -> Slip | None:
    """Highest-EV slip of this type and size under the payout model, or None if too few games. `searched` is what
    `_searched` found, when it already looked at every size at once."""
    regular = [l for l in legs if not l.promo]

    candidates = [_best_per_game(regular)[:size]]
    for promo in (l for l in legs if l.promo):
        candidates.append([promo] + _best_per_game(regular, exclude_game=promo.game_id)[: size - 1])

    if searched is None:
        searched = _searched(legs, model, slip_type, [size])
    if size in searched:
        candidates.append(searched[size])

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
        wanted = [size for size in by_size if not sizes or size in sizes]
        searched = _searched(legs, model, slip_type, wanted)
        for size in wanted:
            slip = best_slip(legs, model, slip_type, size, stake, bonus=bonus, boost=boost, searched=searched)
            if slip:
                slips.append(slip)
    return sorted(slips, key=lambda s: s.ev, reverse=True)
