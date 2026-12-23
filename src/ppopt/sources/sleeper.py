"""Sleeper Picks: its public lines feed, read without an account.

A board is put together from three answers: the markets (one per player and stat, an option per side with its pick
multiplier), the game picker (start times and teams, by game id) and each league's player names, which the markets
carry only as ids. The board keeps just what its leagues need, so a saved one stands alone.
"""

import json
from datetime import datetime, timezone

from ..matching import Config
from ..models import PlatformLine, PromoLeg
from ..progress import RunCancelled
from .http import FetchError, Http, in_window

API = "https://api.sleeper.app"
LINES = f"{API}/lines/available?dynamic=true&include_preseason=true&enable_one_sided_lines=true"
GAMES = f"{API}/scores/lines_game_picker"
PLAYERS = f"{API}/v1/players/{{league}}"
NAMES_KEPT = 24 * 3600  # seconds; a league's names run to megabytes and hardly change

# {the feed's league: ours}: the leagues whose lines and multipliers matched the app (EXPANSION.md §3).
LEAGUES = {"nba": "NBA", "nhl": "NHL"}
LEFT_OUT = {"NFL": "its public NFL feed doesn't match the app", "MLB": "its lines haven't been checked against the app"}
FEED = "Sleeper's public feed"
APP_URL = None  # its board is put together from several answers, so there's no page to save by hand

# What a saved board keeps of each market and option; the rest is mostly players' recent results.
MARKET = ("sport", "subject_id", "game_id", "wager_type", "status", "updated_at")
OPTION = ("outcome", "outcome_value", "payout_multiplier", "status", "game_status", "line_type", "subject_team")


def read_feed(raw: bytes) -> dict:
    """The board in `raw`, as saved. Raises FetchError if it isn't one."""
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = None
    if not isinstance(payload, dict) or not (isinstance(payload.get("lines"), list)
                                             and isinstance(payload.get("games"), dict)
                                             and isinstance(payload.get("players"), dict)):
        raise FetchError("not a Sleeper board")
    return payload


def count(payload: dict) -> int:
    return len(payload["lines"])


def _names(data) -> bool:
    """Whether an answer for a league's names has any: {id: player}."""
    return isinstance(data, dict) and bool(data) and all(isinstance(p, dict) for p in data.values())


def _get(http: Http, url: str, kind: type, kept: float | None = None):
    """The JSON at `url`, which must be a `kind`. A refusal is final (ADR 0005): never retried."""
    try:
        raw = (http.get_kept(url, kept, _names) if kept else http.get_bytes(url, refusal_is_final=True))
        data = json.loads(raw)
    except (FetchError, RunCancelled):
        raise
    except ValueError:
        raise FetchError(f"non-JSON response from {url}") from None
    except Exception as e:  # noqa: BLE001 - a dropped connection or timeout is just a failed fetch
        raise FetchError(f"{e} ({url})") from e
    if not isinstance(data, kind):
        raise FetchError(f"unexpected answer from {url}")
    return data


def _name(player: dict) -> str:
    return player.get("full_name") or f"{player.get('first_name', '')} {player.get('last_name', '')}".strip()


def fetch(http: Http) -> dict:
    """The board, fresh: {"lines": markets, "games": {id: game}, "players": {league: {id: name}}}. Raises FetchError."""
    try:
        return _fetch(http)
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise FetchError(f"its feed changed shape ({type(e).__name__}: {e})") from e


def _fetch(http: Http) -> dict:
    lines = [{**{k: m.get(k) for k in MARKET}, "options": [{k: o.get(k) for k in OPTION} for o in m["options"]]}
             for m in _get(http, LINES, list) if m.get("sport") in LEAGUES]
    wanted = {m["game_id"] for m in lines}
    games = {g["game_id"]: {k: g.get(k) for k in ("status", "start_time")} | {
                 "teams": [_abbreviation((g.get("metadata") or {}).get(side)) for side in ("home_team", "away_team")]}
             for g in _get(http, GAMES, list) if g.get("game_id") in wanted}
    players = {}
    for league in sorted({m["sport"] for m in lines}):
        ids = {m["subject_id"] for m in lines if m["sport"] == league}
        names = _get(http, PLAYERS.format(league=league), dict, kept=NAMES_KEPT)
        players[league] = {i: _name(names[i]) for i in sorted(ids & names.keys())}
    return {"lines": lines, "games": games, "players": players}


def fetch_raw(http: Http) -> bytes:
    """The fresh board as it is saved. Raises FetchError."""
    return json.dumps(fetch(http)).encode()


def _abbreviation(team) -> str:
    """A game's team: an object in some leagues, its abbreviation alone in others."""
    return (team.get("team") if isinstance(team, dict) else team) or ""


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse(
    payload: dict, cfg: Config, sports: list[str], now: datetime, hours: float
) -> tuple[list[PlatformLine], list[PromoLeg]]:
    """Upcoming player lines in `sports`, of the leagues Sleeper is read for. Its promos are a separate feed."""
    lines = []
    for market in payload["lines"]:
        sport = LEAGUES.get(market["sport"])
        if sport not in sports or market.get("status") != "active":
            continue
        options = [o for o in market["options"]
                   if o.get("status") == "active" and o.get("game_status") == "pre_game" and o.get("line_type") == "normal"
                   and o.get("outcome") in ("over", "under")
                   and _number(o.get("payout_multiplier")) and _number(o.get("outcome_value")) is not None]
        if not options:
            continue
        game = payload["games"].get(market["game_id"])
        start, unpriced = None, ""
        if game is None or not game["start_time"]:
            unpriced, abbreviations = "no start time", [options[0].get("subject_team") or ""]
        else:
            start = datetime.fromtimestamp(game["start_time"] / 1000, timezone.utc)
            if game["status"] != "pre_game" or not in_window(start, now, hours):
                continue
            abbreviations = game["teams"]
        teams = frozenset(filter(None, (cfg.resolve_team(sport, a) for a in abbreviations)))
        if start and len(teams) != 2:
            unpriced = "unknown team"
        player = payload["players"].get(market["sport"], {}).get(market["subject_id"])
        if player is None:
            player, unpriced = f"Unknown player {market['subject_id']}", unpriced or "unknown player"
        lines.append(PlatformLine(
            sport=sport,
            teams=teams,
            player=player,
            stat=cfg.platform_stat("sleeper", sport, market["wager_type"]),
            line=float(options[0]["outcome_value"]),
            raw_stat=market["wager_type"].replace("_", " ").title(),
            sides=tuple(o["outcome"] for o in options),
            multipliers={o["outcome"]: float(o["payout_multiplier"]) for o in options},
            start_time=start,
            platform="sleeper",
            unpriced=unpriced,
        ))
    return lines, []
