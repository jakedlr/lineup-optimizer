"""Payout tables, promo adjustments and slip EV.

What a slip pays depends on its platform's payout model: `FixedTable`, `PerPick` or `BaseTable`, which share an interface:
  table                                       {slip type: {size: ...}}, the slips the platform offers
  ev(picks, slip_type, stake, bonus, boost)   (EV in dollars, EV as a fraction of stake); picks are (win probability,
                                              pick multiplier) pairs
  break_even(slip_type, size, boost)          what each pick must be worth (probability x multiplier) for zero EV
  leg_break_even(slip_type, size, m, boost)   the win probability at which a pick with multiplier m breaks even
  leg_value(slip_type, size, p, m)            what legs are ranked by: more is better for such a slip
  cap(slip_type, multipliers)                 the cap on what such a slip pays, when it could pay more
  payout_factor                               the share of the payout shown that EV counts on, where nothing is
                                              guaranteed; None where the payout shown is what a win pays

On a fixed table, a tier table maps number of hits -> payout multiplier on the stake,
e.g. a 6-pick Flex is {6: 25.0, 5: 2.0, 4: 0.4}.
"""

import json
import math
from itertools import product
from pathlib import Path

SLIP_TYPES = ("power", "flex")


def load_payouts(path: str | Path) -> dict[str, dict[int, dict[int, float]]]:
    """Load payouts.json as {slip type: {size: {hits: multiplier}}}."""
    raw = json.loads(Path(path).read_text())
    return {
        slip_type: {
            int(size): {int(hits): float(m) for hits, m in tiers.items()}
            for size, tiers in sizes.items()
        }
        for slip_type, sizes in raw.items()
        if slip_type in SLIP_TYPES
    }


def boost_tiers(tiers: dict[int, float], boost: float) -> dict[int, float]:
    """Apply a lineup boost: tiers paying more than 1x become 1 + boost * (m - 1)."""
    return {hits: 1 + boost * (m - 1) if m > 1 else m for hits, m in tiers.items()}


def hit_distribution(probs: list[float]) -> list[float]:
    """P(exactly k legs hit) for k = 0..n (Poisson-binomial)."""
    dist = [1.0]
    for p in probs:
        nxt = [0.0] * (len(dist) + 1)
        for k, pk in enumerate(dist):
            nxt[k] += pk * (1 - p)
            nxt[k + 1] += pk * p
        dist = nxt
    return dist


def expected_return(probs: list[float], tiers: dict[int, float]) -> float:
    """Expected payout multiple of the stake."""
    dist = hit_distribution(probs)
    return sum(dist[hits] * m for hits, m in tiers.items() if hits < len(dist))


def slip_ev(
    probs: list[float],
    tiers: dict[int, float],
    stake: float,
    bonus: bool = False,
    boost: float | None = None,
) -> tuple[float, float]:
    """(EV in dollars, EV as a fraction of stake) for one slip.

    bonus: free entry, stake not returned, so each tier is worth max(m - 1, 0).
    boost: lineup boost applied to tiers above 1x.
    """
    if bonus and boost is not None:
        raise ValueError("promotions are mutually exclusive: bonus and boost cannot combine")
    if boost is not None:
        tiers = boost_tiers(tiers, boost)
    if bonus:
        pct = expected_return(probs, {h: max(m - 1, 0.0) for h, m in tiers.items()})
    else:
        pct = expected_return(probs, tiers) - 1
    return stake * pct, pct


def break_even(tiers: dict[int, float], size: int, boost: float | None = None) -> float:
    """Per-leg probability at which a cash entry of equal legs has zero EV."""
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if slip_ev([mid] * size, tiers, stake=1, boost=boost)[1] < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


class _ByWorth:
    """Where a pick counts only by its worth, its win probability times its multiplier."""

    payout_factor = None

    def leg_break_even(self, slip_type: str, size: int, m: float, boost: float | None = None) -> float:
        return self.break_even(slip_type, size, boost) / m

    def leg_value(self, slip_type: str, size: int, p: float, m: float) -> float:
        return p * m


class FixedTable(_ByWorth):
    """Pays by size and number of hits (PrizePicks)."""

    def __init__(self, table: dict[str, dict[int, dict[int, float]]]):
        self.table = table

    def ev(self, picks, slip_type: str, stake: float, bonus: bool = False, boost: float | None = None):
        return slip_ev([p for p, _ in picks], self.table[slip_type][len(picks)], stake, bonus=bonus, boost=boost)

    def break_even(self, slip_type: str, size: int, boost: float | None = None) -> float:
        return break_even(self.table[slip_type][size], size, boost)

    def cap(self, slip_type: str, multipliers) -> float | None:
        """The cap (times the stake) on what this slip pays, when it could pay more: never, here."""
        return None


def load_fixed_table(path: str | Path) -> FixedTable:
    return FixedTable(load_payouts(path))


def _sums_of_products(values) -> list[float]:
    """For k = 0..n, the sum over every combination of k values of their product."""
    sums = [1.0]
    for v in values:
        sums = [a + b * v for a, b in zip([*sums, 0.0], [0.0, *sums])]
    return sums


class PerPick(_ByWorth):
    """Pays by the multipliers of the picks that hit (Sleeper). The entry is spread over combinations of the picks:
    `table[slip_type][size]` weights each size of combination, and one made only of hits pays its product."""

    def __init__(self, table: dict[str, dict[int, dict[int, float]]], caps: dict[str, float]):
        self.table, self.caps = table, caps

    def _uncapped(self, slip_type: str, size: int, values) -> float:
        sums = _sums_of_products(values)
        return sum(w * sums[k] / math.comb(size, k) for k, w in self.table[slip_type][size].items() if k < len(sums))

    def payout(self, slip_type: str, size: int, hits) -> float:
        """The multiple of its stake a slip of `size` picks pays when just the picks with these multipliers hit."""
        return min(self._uncapped(slip_type, size, hits), self.caps.get(slip_type, math.inf))

    def cap(self, slip_type: str, multipliers) -> float | None:
        """The cap (times the stake) on what a slip of picks with these multipliers pays, when it could pay more."""
        cap = self.caps.get(slip_type, math.inf)
        return cap if self._uncapped(slip_type, len(multipliers), multipliers) > cap else None

    def ev(self, picks, slip_type: str, stake: float, bonus: bool = False, boost: float | None = None):
        if bonus or boost is not None:
            raise ValueError("promos aren't priced on platforms that pay by the pick yet")
        size = len(picks)
        if self.cap(slip_type, [m for _, m in picks]) is None:
            # Picks from different games are independent, so a product's average is the product of the averages.
            back = self._uncapped(slip_type, size, [p * m for p, m in picks])
        else:  # the cap bites on some outcomes: go through them all (256 at most)
            back = 0.0
            for hits in product((True, False), repeat=size):
                chance = math.prod(p if hit else 1 - p for (p, _), hit in zip(picks, hits))
                back += chance * self.payout(slip_type, size, [m for (_, m), hit in zip(picks, hits) if hit])
        return stake * (back - 1), back - 1

    def break_even(self, slip_type: str, size: int, boost: float | None = None) -> float:
        lo, hi = 0.0, 2.0
        for _ in range(100):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if self._uncapped(slip_type, size, [mid] * size) < 1 else (lo, mid)
        return (lo + hi) / 2


def hit_worths(picks) -> list[float]:
    """For k = 0..n, the chance that just k of the picks hit times the product of those hits' multipliers, summed over
    every such outcome."""
    sums = [1.0]
    for p, m in picks:
        miss, worth = 1 - p, p * m
        sums = [a * miss + b * worth for a, b in zip([*sums, 0.0], [0.0, *sums])]
    return sums


class BaseTable:
    """Pays by size and number of hits, times the multipliers of the picks that hit (Underdog). Winners share a pool,
    so a win may pay less than shown: EV counts `payout_factor` of it."""

    def __init__(self, table: dict[str, dict[int, dict[int, float]]], payout_factor: float):
        self.table, self.payout_factor = table, payout_factor

    def shown(self, slip_type: str, size: int, hits) -> float:
        """The multiple of its stake the app shows for a slip of `size` picks when just those with these multipliers
        hit."""
        return self.table[slip_type][size].get(len(hits), 0.0) * math.prod(hits)

    def cap(self, slip_type: str, multipliers) -> float | None:
        return None

    def slopes(self, slip_type: str, others) -> tuple[float, float]:
        """(hit, miss) for the pick that joins these others: with it, the slip pays back
        hit x (its probability x its multiplier) + miss x (1 - its probability), on average, per unit staked."""
        pays, sums = self.table[slip_type][len(others) + 1], hit_worths(others)
        return (self.payout_factor * sum(pays.get(k + 1, 0.0) * s for k, s in enumerate(sums)),
                self.payout_factor * sum(pays.get(k, 0.0) * s for k, s in enumerate(sums)))

    def _beside_even_legs(self, slip_type: str, size: int) -> tuple[float, float]:
        return self.slopes(slip_type, [(self.break_even(slip_type, size), 1.0)] * (size - 1))

    def leg_break_even(self, slip_type: str, size: int, m: float, boost: float | None = None) -> float:
        """Beside legs that just break even. More than 1 when even a certain hit pays too little."""
        hit, miss = self._beside_even_legs(slip_type, size)
        return (1 - miss) / (hit * m - miss) if hit * m > 1 else max(1.0, 1 / (hit * m)) + 1e-9

    def leg_value(self, slip_type: str, size: int, p: float, m: float) -> float:
        hit, miss = self._beside_even_legs(slip_type, size)
        return hit * p * m + miss * (1 - p)

    def ev(self, picks, slip_type: str, stake: float, bonus: bool = False, boost: float | None = None):
        if bonus or boost is not None:
            raise ValueError("promos aren't priced on platforms that pay by the pick yet")
        sums = hit_worths(picks)
        pays = self.table[slip_type][len(picks)]
        share = self.payout_factor * sum(m * sums[k] for k, m in pays.items()) - 1
        return stake * share, share

    def break_even(self, slip_type: str, size: int, boost: float | None = None) -> float:
        return break_even({k: pays * self.payout_factor for k, pays in self.table[slip_type][size].items()}, size)


def load_base_table(path: str | Path) -> BaseTable:
    """A base table and its payout factor (underdog_payouts.json) as a payout model."""
    raw = json.loads(Path(path).read_text())
    factor = raw.get("payout_factor") if isinstance(raw, dict) else None
    if type(factor) not in (int, float) or not 0 < factor <= 2:
        raise ValueError("payout_factor needs a number above 0 and at most 2 (0.95 means 95%)")
    return BaseTable(load_payouts(path), float(factor))


def load_per_pick(path: str | Path) -> PerPick:
    """A per-pick payout file (sleeper_payouts.json) as its payout model."""
    raw = {k: v for k, v in json.loads(Path(path).read_text()).items() if not k.startswith("_")}
    caps = {slip_type: float(cap) for slip_type, cap in raw.pop("caps", {}).items()}
    return PerPick({slip_type: {int(size): {int(k): float(w) for k, w in weights.items()}
                                for size, weights in sizes.items()}
                    for slip_type, sizes in raw.items()}, caps)
