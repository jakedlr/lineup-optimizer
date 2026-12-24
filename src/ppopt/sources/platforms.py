"""The platforms the engine can price: each one's entry in platforms.json, joined to the adapter that reads its board.

An adapter is a module in this package with:
  FEED                                    what its board is read from, in words
  APP_URL                                 where to save a board by hand for uploading, or None if it can't be
  FEED_PROMOS                             an example of the promo lines its feed has, or None if they aren't read
  LEFT_OUT                                {league: why its lines aren't read}
  fetch_raw(http) -> bytes                the board, or FetchError
  read_feed(raw) -> payload               the board parsed and checked, or FetchError
  count(payload) -> int                   how many lines or projections it holds
  parse(payload, cfg, sports, now, hours) -> (lines, promos)   PlatformLines and feed PromoLegs in the window
It knows nothing of pricing, payouts or other platforms.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

from ..matching import config_file
from ..payouts import BaseTable, FixedTable, PerPick, load_base_table, load_fixed_table, load_per_pick
from . import prizepicks, sleeper, underdog

ADAPTERS = {"prizepicks": prizepicks, "sleeper": sleeper, "underdog": underdog}
PAYOUT_MODELS = {"fixed_table": load_fixed_table, "per_pick": load_per_pick, "base_table": load_base_table}
_REQUIRED = ("name", "payout_model", "payouts")
PROMO_KINDS = {"bonus": "a bonus entry", "boost": "a boost", "legs": "a promo leg"}  # and what each is called


@dataclass(frozen=True)
class PromoRule:
    """How sure the engine is of what one kind of promo pays on a platform."""

    confirmed: bool = False
    assumed: str = ""  # what the pricing takes the rule to be, while it isn't confirmed
    credit: str = ""  # which winnings are paid as credit instead of cash, if any

    @property
    def note(self) -> str:
        """What to say beside a promo of this kind; "" when there's nothing to warn of."""
        parts = [] if self.confirmed else [f"Rule not confirmed: {self.assumed or 'priced as on PrizePicks'}."]
        if self.credit:
            parts.append(f"Paid as credit: {self.credit}. EV counts credit at face value.")
        return " ".join(parts)


@dataclass(frozen=True)
class Platform:
    id: str
    name: str
    payout_model: str
    payouts: str  # the payout table's file name, overridable from config/ like any other
    adapter: ModuleType
    slip_names: dict[str, str] = field(default_factory=dict)  # {"power" | "flex": the platform's own name for it}
    promos: dict[str, PromoRule] = field(default_factory=dict)  # the kinds of promo a run can price on it
    problem: str = ""  # why its payouts file can't be used: it can't be priced, but the other platforms can

    def payout_model_at(self, root: str | Path, file: str | Path | None = None) -> FixedTable | PerPick | BaseTable:
        """Its payout model, from its payouts file (or `file` instead)."""
        return PAYOUT_MODELS[self.payout_model](file or config_file(root, self.payouts))

    def slips(self, root: str | Path) -> list[tuple[str, int]]:
        """The slips it offers, as (slip type, size): none when its payouts file can't be used."""
        return [] if self.problem else [(t, n) for t, sizes in self.payout_model_at(root).table.items() for n in sizes]

    def offers(self, root: str | Path, slip_type: str, size: int, file: str | Path | None = None) -> bool:
        if self.problem and file is None:
            return False
        return size in self.payout_model_at(root, file).table.get(slip_type, {})

    def refuses(self, bonus: bool, boost: float | None, promo_legs) -> str:
        """Why it can't price the promo asked for, or ""."""
        asked = {"bonus": bonus, "boost": boost is not None, "legs": bool(promo_legs)}
        kind = next((k for k, wanted in asked.items() if wanted and k not in self.promos), None)
        return f"{PROMO_KINDS[kind]} isn't priced on {self.name}" if kind else ""

    def promo_note(self, kind: str) -> str:
        return self.promos[kind].note if kind in self.promos else ""

    def slip_name(self, slip_type: str) -> str:
        return self.slip_names.get(slip_type, slip_type.title())


def _promo_rules(pid: str, value) -> dict[str, PromoRule]:
    """An entry's `promos`: a rule per kind. In a file from before the kinds, true is all of them and false none."""
    if isinstance(value, bool):
        return {kind: PromoRule(confirmed=True) for kind in PROMO_KINDS} if value else {}
    if not isinstance(value, dict) or not all(isinstance(rule, dict) for rule in value.values()):
        raise ValueError(f"platforms.json: {pid}'s promos need an object with a rule for each kind")
    if unknown := [k for k in value if k not in PROMO_KINDS]:
        raise ValueError(f"platforms.json: {pid} has an unknown kind of promo {unknown[0]!r}; "
                         f"choose from {', '.join(PROMO_KINDS)}")
    return {kind: PromoRule(rule.get("confirmed") is True, str(rule.get("assumed", "")), str(rule.get("credit", "")))
            for kind, rule in value.items()}


def _payouts_problem(payout_model: str, path: Path) -> str:
    """Why a payouts file can't be used, or "". Every slip it lists must have a break-even."""
    try:
        model = PAYOUT_MODELS[payout_model](path)
        slips = [(t, n) for t, sizes in model.table.items() for n in sizes]
        if not slips:
            return "it has no payouts"
        for slip_type, size in slips:
            model.break_even(slip_type, size)
            if not model.table[slip_type][size]:
                return f"{slip_type} {size} has no payouts"
    except (ValueError, TypeError, AttributeError, KeyError, ZeroDivisionError) as e:
        return str(e) if isinstance(e, ValueError) else f"it isn't laid out like the built-in one ({type(e).__name__}: {e})"
    return ""


def load_platforms(root: str | Path) -> dict[str, Platform]:
    """{id: Platform} from platforms.json (or its override). Raises ValueError saying what's wrong with it."""
    try:
        entries = json.loads(config_file(root, "platforms.json").read_text())
    except ValueError as e:
        raise ValueError(f"platforms.json: not valid JSON ({e})") from e
    if not isinstance(entries, dict):
        raise ValueError("platforms.json: needs an object with one entry per platform")
    platforms = {}
    for pid, entry in entries.items():
        if pid.startswith("_"):
            continue
        if not isinstance(entry, dict):
            raise ValueError(f"platforms.json: {pid} needs an object")
        if missing := [f for f in _REQUIRED if f not in entry]:
            raise ValueError(f"platforms.json: {pid} is missing {', '.join(missing)}")
        if entry["payout_model"] not in PAYOUT_MODELS:
            raise ValueError(f"platforms.json: {pid} has an unknown payout model {entry['payout_model']!r}; "
                             f"choose from {', '.join(PAYOUT_MODELS)}")
        if not isinstance(entry["payouts"], str) or not entry["payouts"]:
            raise ValueError(f"platforms.json: {pid}'s payouts must name a file")
        if not config_file(root, entry["payouts"]).is_file():
            raise ValueError(f"platforms.json: {pid}'s payouts file {entry['payouts']} doesn't exist")
        if pid not in ADAPTERS:
            raise ValueError(f"platforms.json: {pid} has no board reader")
        problem = _payouts_problem(entry["payout_model"], config_file(root, entry["payouts"]))
        platforms[pid] = Platform(pid, *(entry[f] for f in _REQUIRED), adapter=ADAPTERS[pid],
                                  slip_names=entry.get("slip_names", {}), promos=_promo_rules(pid, entry.get("promos", pid == "prizepicks")),
                                  problem=problem and f"{entry['payouts']} can't be used: {problem}")
    if "prizepicks" not in platforms:
        raise ValueError("platforms.json: no entry for prizepicks")
    return platforms
