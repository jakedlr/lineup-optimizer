"""The platforms the engine can price: each one's entry in platforms.json, joined to the adapter that reads its board.

An adapter is a module in this package with:
  fetch(http) -> dict | list                          the raw board, or FetchError
  parse(payload, cfg, sports, now, hours) -> (lines, promos)   PlatformLines and feed PromoLegs in the window
It knows nothing of pricing, payouts or other platforms.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from ..matching import config_file
from . import prizepicks

ADAPTERS = {"prizepicks": prizepicks}
PAYOUT_MODELS = ("fixed_table",)
_REQUIRED = ("name", "payout_model", "payouts")


@dataclass(frozen=True)
class Platform:
    id: str
    name: str
    payout_model: str
    payouts: str  # the payout table's file name, overridable from config/ like any other
    adapter: ModuleType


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
        platforms[pid] = Platform(pid, *(entry[f] for f in _REQUIRED), adapter=ADAPTERS[pid])
    if "prizepicks" not in platforms:
        raise ValueError("platforms.json: no entry for prizepicks")
    return platforms
