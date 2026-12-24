"""Join platform lines to sportsbook markets and price them."""

from collections import defaultdict

from .matching import Config, game_id
from .models import BookMarket, Leg, PlatformLine, PromoLeg
from .odds import DEVIG_METHODS, devig
from .promo_model import reprice

WORST = "worst"
PRICING_METHODS = (WORST, *DEVIG_METHODS)  # worst-case devig first: it is the default


class PromoError(ValueError):
    """A --promoLeg could not be priced."""


def _same_line(a: float, b: float) -> bool:
    return abs(a - b) < 1e-9


def _index(markets: list[BookMarket], cfg: Config) -> dict[tuple, list[BookMarket]]:
    idx = defaultdict(list)
    for m in markets:
        idx[(m.sport, m.teams, cfg.player_key(m.player), m.stat)].append(m)
    return idx


def _leg(sport, teams, player, stat, line, book_over: dict[str, float], side: str, **kw) -> Leg:
    flip = (lambda p: p) if side == "over" else (lambda p: 1 - p)
    return Leg(
        sport=sport,
        game_id=game_id(sport, teams),
        player=player,
        stat=stat,
        line=line,
        side=side,
        prob=flip(sum(book_over.values()) / len(book_over)),
        book_probs={b: flip(p) for b, p in book_over.items()},
        **kw,
    )


def _price_under(method: str, price, sides) -> Leg:
    """The side worth more (probability x pick multiplier) of those the platform allows, priced under one devig
    method or under worst-case devig: each side's least likely pricing. `price(method, side)` prices a side."""
    methods = DEVIG_METHODS if method == WORST else (method,)
    priced = (min((price(m, side) for m in methods), key=lambda leg: leg.prob) for side in sides)
    return max(priced, key=lambda leg: leg.worth)


def price_lines(
    lines: list[PlatformLine], markets: list[BookMarket], cfg: Config, method: str = WORST
) -> tuple[list[Leg], list[tuple[PlatformLine, str]]]:
    """Price standard half-point lines against exact, two-sided book lines.

    Returns (legs, unmatched) where unmatched pairs each skipped line with a reason.
    Each priced line yields one leg, on the side worth more.
    """
    idx = _index(markets, cfg)
    legs, unmatched = [], []
    for line in lines:
        if line.unpriced:
            unmatched.append((line, line.unpriced))
            continue
        if line.odds_type != "standard":
            unmatched.append((line, "not standard"))
            continue
        if line.line % 1 != 0.5:
            unmatched.append((line, "not a half-point line" if line.line % 1 else "whole-number line"))
            continue
        if line.stat is None:
            unmatched.append((line, "unmapped stat"))
            continue
        candidates = idx.get((line.sport, line.teams, cfg.player_key(line.player), line.stat), [])
        if not candidates:
            unmatched.append((line, "no book market"))
            continue
        exact = [m for m in candidates if _same_line(m.line, line.line)]
        if not exact:
            unmatched.append((line, "no exact line"))
            continue
        two_sided = [m for m in exact if m.two_sided]
        if not two_sided:
            unmatched.append((line, "one-sided only"))
            continue
        legs.append(_price_under(method, lambda meth, side: _leg(
            line.sport, line.teams, line.player, line.stat, line.line,
            {m.book: devig(m.over_odds, m.under_odds, meth)[0] for m in two_sided}, side=side,
            platform=line.platform, multiplier=line.multipliers.get(side, 1.0),
        ), line.sides))
    return legs, unmatched


def price_promo(
    promo: PromoLeg, markets: list[BookMarket], cfg: Config, method: str = WORST
) -> Leg:
    """Price a manually entered promo leg.

    Per book: use the exact line if offered, otherwise reprice from the book's main
    line (the two-sided line closest to 50/50) via the stat's distribution model.
    """
    if promo.line % 1 != 0.5:
        raise PromoError("not a half-point line" if promo.line % 1 else "whole-number line")
    if not any(m.sport == promo.sport and m.teams == promo.teams for m in markets):
        raise PromoError(f"no book odds for game {'/'.join(sorted(promo.teams))} ({promo.sport})")
    candidates = _index(markets, cfg).get((promo.sport, promo.teams, cfg.player_key(promo.player), promo.stat), [])
    if not candidates:
        raise PromoError(f"no book odds for {promo.player} {promo.stat}")
    two_sided = [m for m in candidates if m.two_sided]
    if not two_sided:
        raise PromoError(f"{promo.player} {promo.stat} has no two-sided book odds")

    model, cv = cfg.stat_model(promo.sport, promo.stat)

    def price(method: str, side: str) -> Leg:
        by_book = defaultdict(list)
        for m in two_sided:
            by_book[m.book].append((m, devig(m.over_odds, m.under_odds, method)[0]))

        book_over, modelled = {}, False
        for book, priced in by_book.items():
            exact = [p for m, p in priced if _same_line(m.line, promo.line)]
            if exact:
                book_over[book] = exact[0]
                continue
            main, p_over = min(priced, key=lambda mp: abs(mp[1] - 0.5))
            book_over[book] = reprice(main.line, p_over, promo.line, "over", model, cv)
            modelled = True

        return _leg(
            promo.sport, promo.teams, promo.player, promo.stat, promo.line, book_over,
            side=side, promo=True, modelled=modelled, promo_type=promo.promo_type,
            platform=promo.platform, multiplier=promo.multiplier or 1.0,
        )

    return _price_under(method, price, (promo.side,))
