"""Payout tables, promo adjustments and slip EV.

What a slip pays depends on its platform's payout model: `FixedTable`, `PerPick` or `BaseTable`, which share an interface:
  table                                       {slip type: {size: ...}}, the slips the platform offers
  ev(picks, slip_type, stake, bonus, boost,   (EV in dollars, EV as a fraction of stake); picks are (win probability,
     promo_pick)                              pick multiplier) pairs, `promo_pick` whether one of them is a promo leg
  break_even(slip_type, size, boost)          what each pick must be worth (probability x multiplier) for zero EV
  leg_break_even(slip_type, size, m, boost,   the win probability at which a pick with multiplier m breaks even
                 promo_pick)
  leg_value(slip_type, size, p, m, boost,     what legs are ranked by: more is better for such a slip
            promo_pick)
  cap(slip_type, multipliers, promo_pick)     the cap on what such a slip pays, when it could pay more
  EVEN                                        the multiplier of a usual pick
  payout_factor                               the share of the payout shown that EV counts on, where nothing is
                                              guaranteed; None where the payout shown is what a win pays

On a fixed table, a tier table maps number of hits -> payout multiplier on the stake,
e.g. a 6-pick Flex is {6: 25.0, 5: 2.0, 4: 0.4}.
"""

import json
import math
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
        raise ValueError("promos are mutually exclusive: bonus and boost cannot combine")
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
    EVEN = 1.0

    def leg_break_even(self, slip_type: str, size: int, m: float, boost: float | None = None,
                       promo_pick: bool = False) -> float:
        return self.break_even(slip_type, size, boost) / m

    def leg_value(self, slip_type: str, size: int, p: float, m: float, boost: float | None = None,
                  promo_pick: bool = False) -> float:
        return p * m


def promo_worth(bonus: bool, boost: float | None):
    """What a payout (a multiple of the stake) is worth under a promo. A boost raises the profit, not the stake; a
    bonus entry pays the profit alone."""
    if bonus and boost is not None:
        raise ValueError("promos are mutually exclusive: bonus and boost cannot combine")
    if bonus:
        return lambda paid: max(paid - 1, 0.0)
    if boost is not None:
        return lambda paid: 1 + boost * (paid - 1) if paid > 1 else paid
    return lambda paid: paid


class _Beside:
    """Adds, to a model whose picks pay their own multipliers, the slip as its last pick sees it. The model says what
    each outcome of the other picks pays: `_outcomes(slip_type, others, promo_pick)` gives (chance, a, b, miss) for
    each, where the slip pays a + b x m if the last pick (multiplier m) hits, and `miss` if it doesn't."""

    EVEN = 1.0  # the multiplier of a usual pick, whose slips give the break-even

    def beside(self, slip_type: str, others, bonus: bool = False, boost: float | None = None, promo_pick: bool = False):
        """back(p, m): what the slip pays back on average, per unit staked, with this pick beside the others."""
        worth, limit = promo_worth(bonus, boost), self.limit(slip_type)
        outcomes = self._outcomes(slip_type, others, promo_pick)
        missed = sum(chance * worth(min(miss, limit)) for chance, _, _, miss in outcomes)
        seen: dict[float, float] = {}

        def back(p: float, m: float) -> float:
            if m not in seen:
                seen[m] = sum(chance * worth(min(a + b * m, limit)) for chance, a, b, _ in outcomes)
            return p * seen[m] + (1 - p) * missed

        return back

    def _promo_ev(self, picks, slip_type: str, stake: float, bonus: bool, boost: float | None, promo_pick: bool):
        *others, last = picks
        share = self.beside(slip_type, others, bonus, boost, promo_pick)(*last) - (0 if bonus else 1)
        return stake * share, share

    def _boosted_break_even(self, slip_type: str, size: int, boost: float) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            low = self._promo_ev([(mid, self.EVEN)] * size, slip_type, 1, False, boost, False)[1] < 0
            lo, hi = (mid, hi) if low else (lo, mid)
        return (lo + hi) / 2 * self.EVEN

    def _beside_even_legs(self, slip_type: str, size: int, boost: float | None, promo_pick: bool):
        """`back` beside usual legs that just break even. Kept: every leg on a board asks for the same one or two."""
        key = (slip_type, size, boost, promo_pick)
        if key not in self._even:
            even = (self.break_even(slip_type, size, boost) / self.EVEN, self.EVEN)
            self._even[key] = self.beside(slip_type, [even] * (size - 1), boost=boost, promo_pick=promo_pick)
        return self._even[key]

    def _leg_break_even(self, slip_type: str, size: int, m: float, boost: float | None, promo_pick: bool) -> float:
        """Beside legs that just break even. More than 1 when even a certain hit pays too little. A promo pick bears
        what its slip loses by it."""
        back = self._beside_even_legs(slip_type, size, boost, promo_pick)
        hit, miss = back(1, m), back(0, m)
        return (1 - miss) / (hit - miss) if hit > 1 else 1 / hit + 1e-9


class FixedTable(_ByWorth):
    """Pays by size and number of hits (PrizePicks)."""

    def __init__(self, table: dict[str, dict[int, dict[int, float]]]):
        self.table = table

    def ev(self, picks, slip_type: str, stake: float, bonus: bool = False, boost: float | None = None,
           promo_pick: bool = False):
        return slip_ev([p for p, _ in picks], self.table[slip_type][len(picks)], stake, bonus=bonus, boost=boost)

    def break_even(self, slip_type: str, size: int, boost: float | None = None) -> float:
        return break_even(self.table[slip_type][size], size, boost)

    def cap(self, slip_type: str, multipliers, promo_pick: bool = False) -> float | None:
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


class PerPick(_Beside, _ByWorth):
    """Pays by the multipliers of the picks that hit (Sleeper). The entry is spread over combinations of the picks:
    `table[slip_type][size]` weights each size of combination, and one made only of hits pays its product. The weights
    count a bonus for size, which a slip with a promo pick doesn't get: there they add up to 1, the entry itself."""

    EVEN = 1.78

    def __init__(self, table: dict[str, dict[int, dict[int, float]]], caps: dict[str, float]):
        self.table, self.caps, self._even = table, caps, {}

    def _weights(self, slip_type: str, size: int, promo_pick: bool) -> dict[int, float]:
        weights = self.table[slip_type][size]
        if not promo_pick:
            return weights
        whole = max(1.0, sum(weights.values()))
        return {k: w / whole for k, w in weights.items()}

    def limit(self, slip_type: str) -> float:
        return self.caps.get(slip_type, math.inf)

    def _outcomes(self, slip_type: str, others, promo_pick: bool):
        size = len(others) + 1
        weights = {k: w / math.comb(size, k) for k, w in self._weights(slip_type, size, promo_pick).items()}
        states = [(1.0, [1.0])]  # of the picks so far: (chance, its hits' sums of products)
        for p, m in others:
            states = [(chance * q, [a + b * m for a, b in zip([*sums, 0.0], [0.0, *sums])] if hit else [*sums, 0.0])
                      for chance, sums in states for hit, q in ((True, p), (False, 1 - p))]
        found = []
        for chance, sums in states:
            without = sum(w * sums[k] for k, w in weights.items() if k < size)
            found.append((chance, without, sum(w * sums[k - 1] for k, w in weights.items()), without))
        return found

    def _uncapped(self, slip_type: str, size: int, values, promo_pick: bool = False) -> float:
        sums = _sums_of_products(values)
        return sum(w * sums[k] / math.comb(size, k)
                   for k, w in self._weights(slip_type, size, promo_pick).items() if k < len(sums))

    def payout(self, slip_type: str, size: int, hits, promo_pick: bool = False) -> float:
        """The multiple of its stake a slip of `size` picks pays when just the picks with these multipliers hit."""
        return min(self._uncapped(slip_type, size, hits, promo_pick), self.limit(slip_type))

    def cap(self, slip_type: str, multipliers, promo_pick: bool = False) -> float | None:
        """The cap (times the stake) on what a slip of picks with these multipliers pays, when it could pay more."""
        cap = self.limit(slip_type)
        return cap if self._uncapped(slip_type, len(multipliers), multipliers, promo_pick) > cap else None

    def ev(self, picks, slip_type: str, stake: float, bonus: bool = False, boost: float | None = None,
           promo_pick: bool = False):
        if bonus or boost is not None or self.cap(slip_type, [m for _, m in picks], promo_pick) is not None:
            return self._promo_ev(picks, slip_type, stake, bonus, boost, promo_pick)  # outcome by outcome
        # Picks from different games are independent, so a product's average is the product of the averages.
        back = self._uncapped(slip_type, len(picks), [p * m for p, m in picks], promo_pick)
        return stake * (back - 1), back - 1

    def break_even(self, slip_type: str, size: int, boost: float | None = None) -> float:
        if boost is not None:
            return self._boosted_break_even(slip_type, size, boost)
        lo, hi = 0.0, 2.0
        for _ in range(100):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if self._uncapped(slip_type, size, [mid] * size) < 1 else (lo, mid)
        return (lo + hi) / 2

    def leg_break_even(self, slip_type: str, size: int, m: float, boost: float | None = None,
                       promo_pick: bool = False) -> float:
        if boost is None and not promo_pick:
            return super().leg_break_even(slip_type, size, m)
        return self._leg_break_even(slip_type, size, m, boost, promo_pick)

    def leg_value(self, slip_type: str, size: int, p: float, m: float, boost: float | None = None,
                  promo_pick: bool = False) -> float:
        return self._beside_even_legs(slip_type, size, boost, promo_pick)(p, m)


def hit_worths(picks) -> list[float]:
    """For k = 0..n, the chance that just k of the picks hit times the product of those hits' multipliers, summed over
    every such outcome."""
    sums = [1.0]
    for p, m in picks:
        miss, worth = 1 - p, p * m
        sums = [a * miss + b * worth for a, b in zip([*sums, 0.0], [0.0, *sums])]
    return sums


class BaseTable(_Beside):
    """Pays by size and number of hits, times the multipliers of the picks that hit (Underdog). Winners share a pool,
    so a win may pay less than shown: EV counts `payout_factor` of it."""

    def __init__(self, table: dict[str, dict[int, dict[int, float]]], payout_factor: float):
        self.table, self.payout_factor, self._even = table, payout_factor, {}

    def shown(self, slip_type: str, size: int, hits) -> float:
        """The multiple of its stake the app shows for a slip of `size` picks when just those with these multipliers
        hit."""
        return self.table[slip_type][size].get(len(hits), 0.0) * math.prod(hits)

    def limit(self, slip_type: str) -> float:
        return math.inf

    def cap(self, slip_type: str, multipliers, promo_pick: bool = False) -> float | None:
        return None

    def _outcomes(self, slip_type: str, others, promo_pick: bool = False):
        pays = self.table[slip_type][len(others) + 1]
        states = [(1.0, 0, self.payout_factor)]  # of the picks so far: (chance, hits, their product x the factor)
        for p, m in others:
            states = [s for chance, k, x in states for s in ((chance * p, k + 1, x * m), (chance * (1 - p), k, x))]
        return [(chance, 0.0, pays.get(k + 1, 0.0) * x, pays.get(k, 0.0) * x) for chance, k, x in states]

    def ev(self, picks, slip_type: str, stake: float, bonus: bool = False, boost: float | None = None,
           promo_pick: bool = False):
        if bonus or boost is not None:
            return self._promo_ev(picks, slip_type, stake, bonus, boost, promo_pick)
        sums = hit_worths(picks)
        pays = self.table[slip_type][len(picks)]
        share = self.payout_factor * sum(m * sums[k] for k, m in pays.items()) - 1
        return stake * share, share

    def break_even(self, slip_type: str, size: int, boost: float | None = None) -> float:
        tiers = {k: pays * self.payout_factor for k, pays in self.table[slip_type][size].items()}
        return break_even(tiers, size, boost)

    def leg_break_even(self, slip_type: str, size: int, m: float, boost: float | None = None,
                       promo_pick: bool = False) -> float:
        return self._leg_break_even(slip_type, size, m, boost, promo_pick)

    def leg_value(self, slip_type: str, size: int, p: float, m: float, boost: float | None = None,
                  promo_pick: bool = False) -> float:
        return self._beside_even_legs(slip_type, size, boost, promo_pick)(p, m)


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
