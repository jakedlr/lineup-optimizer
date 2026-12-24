"""The platforms the engine can price: each one's entry in platforms.json, joined to the adapter that reads its board.

An adapter is a module in this package with:
  FEED                                    what its board is read from, in words
  APP_URL                                 where to save a board by hand for uploading, or None if it can't be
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


@dataclass(frozen=True)
class Platform:
    id: str
    name: str
    payout_model: str
    payouts: str  # the payout table's file name, overridable from config/ like any other
    adapter: ModuleType
    slip_names: dict[str, str] = field(default_factory=dict)  # {"power" | "flex": the platform's own name for it}
    promos: bool = False  # whether a run can price promos on it

    def payout_model_at(self, root: str | Path, file: str | Path | None = None) -> FixedTable | PerPick | BaseTable:
        """Its payout model, from its payouts file (or `file` instead)."""
        return PAYOUT_MODELS[self.payout_model](file or config_file(root, self.payouts))

    def offers(self, root: str | Path, slip_type: str, size: int, file: str | Path | None = None) -> bool:
        return size in self.payout_model_at(root, file).table.get(slip_type, {})

    def slip_name(self, slip_type: str) -> str:
        return self.slip_names.get(slip_type, slip_type.title())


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
        if entry["payout_model"] == "base_table":  # its payout factor is there to be edited
            try:
                load_base_table(config_file(root, entry["payouts"]))
            except ValueError as e:
                raise ValueError(f"{entry['payouts']}: {e}") from e
        if pid not in ADAPTERS:
            raise ValueError(f"platforms.json: {pid} has no board reader")
        platforms[pid] = Platform(pid, *(entry[f] for f in _REQUIRED), adapter=ADAPTERS[pid],
                                  slip_names=entry.get("slip_names", {}), promos=entry.get("promos", pid == "prizepicks") is True)  # a file from before `promos`
    if "prizepicks" not in platforms:
        raise ValueError("platforms.json: no entry for prizepicks")
    return platforms
