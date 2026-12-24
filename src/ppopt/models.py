"""Shared data types."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable


@dataclass(frozen=True)
class Leg:
    """A priced pick on one platform."""

    sport: str
    game_id: str
    player: str
    stat: str
    line: float
    side: str  # "over" or "under"
    prob: float  # true win probability, averaged across books
    book_probs: dict[str, float] = field(default_factory=dict, compare=False, hash=False)
    promo: bool = False
    modelled: bool = False  # probability extrapolated to a non-matching (promo) line
    promo_type: str = ""  # e.g. "taco", "manual"
    platform: str = "prizepicks"
    multiplier: float = 1.0  # its pick multiplier; 1.0 where every pick pays alike

    @property
    def worth(self) -> float:
        """What the pick brings a slip on average, as a share of its stake: legs and sides are ranked by it."""
        return self.prob * self.multiplier

    @property
    def disagreement(self) -> float:
        """Spread between the most and least bullish book."""
        if len(self.book_probs) < 2:
            return 0.0
        return max(self.book_probs.values()) - min(self.book_probs.values())


@dataclass(frozen=True)
class PlatformLine:
    """One line on a platform's board, as produced by its adapter."""

    sport: str
    teams: frozenset[str]
    player: str
    stat: str | None  # canonical stat, None if the platform's own name for it is unmapped
    line: float
    odds_type: str = "standard"
    raw_stat: str = ""
    sides: tuple[str, ...] = ("over", "under")  # sides the platform allows
    start_time: datetime | None = None
    promo_type: str = ""  # PrizePicks discount_name, e.g. "taco"
    promo_line: float | None = None  # discounted (flash sale) line
    platform: str = "prizepicks"
    multipliers: dict[str, float] = field(default_factory=dict, compare=False, hash=False)  # side -> pick multiplier
    unpriced: str = ""  # why its platform's own data rules the line out, e.g. "no start time"


@dataclass(frozen=True)
class BookMarket:
    """One sportsbook player-prop line, as produced by a book adapter."""

    book: str
    sport: str
    teams: frozenset[str]
    player: str
    stat: str
    line: float
    over_odds: float | None
    under_odds: float | None

    @property
    def two_sided(self) -> bool:
        return self.over_odds is not None and self.under_odds is not None


@dataclass(frozen=True)
class PromoLeg:
    """A promo pick, from a platform's feed or entered by hand (--promoLeg)."""

    sport: str
    teams: frozenset[str]
    player: str
    stat: str
    line: float
    side: str
    promo_type: str = "manual"
    platform: str = "prizepicks"
    multiplier: float | None = None  # its pick multiplier; None: what a usual pick on its platform pays


@dataclass(frozen=True)
class Slip:
    slip_type: str
    legs: tuple[Leg, ...]
    ev: float  # dollars
    ev_pct: float  # fraction of stake

    @property
    def size(self) -> int:
        return len(self.legs)


def changes_some(patch, nullable: Iterable[str] = ()):
    """A settings patch's check (a pydantic model's after-validator): it changes at least one setting, and none of
    them to null but those `nullable`."""
    if not patch.model_fields_set:
        raise ValueError("change at least one setting")
    if nulls := sorted(f for f in patch.model_fields_set - set(nullable) if getattr(patch, f) is None):
        raise ValueError(f"{', '.join(nulls)} can't be null")
    return patch
