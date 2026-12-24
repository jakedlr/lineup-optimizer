"""Sleeper Picks: its public lines feed, read without an account.

A board is put together from three answers: the markets (one per player and stat, an option per side with its pick
multiplier), the game picker (start times and teams, by game id) and each league's player names, which the markets
carry only as ids. Its promos are a fourth answer, laid out like the markets. The board keeps just what its leagues need, so a saved one stands alone.
"""

import json
from datetime import datetime, timezone

from ..matching import Config
from ..models import PlatformLine, PromoLeg
from .http import FetchError, Http, ask, feed_shape, in_window, number

API = "https://api.sleeper.app"
LINES = f"{API}/lines/available?dynamic=true&include_preseason=true&enable_one_sided_lines=true"
PROMOS = f"{API}/lines/promos?enable_one_sided_lines=true"
GAMES = f"{API}/scores/lines_game_picker"
PLAYERS = f"{API}/v1/players/{{league}}"
NAMES_KEPT = 24 * 3600  # seconds; a league's names run to megabytes and hardly change

# {the feed's league: ours}: the leagues whose lines and multipliers matched the app (docs/EXPANSION.md §3).
LEAGUES = {"nba": "NBA", "nhl": "NHL"}
LEFT_OUT = {"NFL": "its public NFL feed doesn't match the app", "MLB": "its lines haven't been checked against the app"}
FEED = "Sleeper's public feed"
FEED_PROMOS = "free picks"  # what its feed's promo lines are, e.g.
APP_URL = None  # its board is put together from several answers, so there's no page to save by hand

# What a saved board keeps of each market and option; the rest is mostly players' recent results.
MARKET = ("sport", "subject_id", "game_id", "wager_type", "status", "updated_at")
OPTION = ("outcome", "outcome_value", "payout_multiplier", "status", "game_status", "line_type", "subject_team")

# {the feed's kind of promo: its name here}. Both are on the over alone, though the feed lists an under beside it. One of
# another kind is left out: which side it's on isn't known.
PROMO_TYPES = {"line_discount": "free pick", "over_boost": "boosted pick"}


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


def _name(player: dict) -> str:
    return player.get("full_name") or f"{player.get('first_name', '')} {player.get('last_name', '')}".strip()


def fetch(http: Http) -> dict:
    """The board, fresh: {"lines": markets, "games": {id: game}, "players": {league: {id: name}},
    "promos": markets}. Without its promos it's still a board: `missing` says why. Raises FetchError."""
    with feed_shape():
        return _fetch(http)


def _fetch(http: Http) -> dict:
    lines = [_kept(m) for m in ask(http, LINES, list) if m.get("sport") in LEAGUES]
    games = {g["game_id"]: {k: g.get(k) for k in ("status", "start_time")} | {
                 "teams": [_abbreviation((g.get("metadata") or {}).get(side)) for side in ("home_team", "away_team")]}
             for g in ask(http, GAMES, list) if g.get("game_id")}
    names = {league: ask(http, PLAYERS.format(league=league), dict, kept=NAMES_KEPT, usable=_names)
             for league in sorted({m["sport"] for m in lines})}
    promos, missing = [], {}
    try:  # last, so a refusal here leaves nothing else to ask for
        with feed_shape():
            promos = [{**_kept(m), "options": [{**_kept_option(o), "promotion_type": (o.get("metadata") or {}).get("promotion_type")}
                                               for o in m["options"]]}
                      for m in ask(http, PROMOS, list) if m.get("sport") in LEAGUES and _is_promo(m)]
    except FetchError as e:
        missing = {"promos": str(e)}
    listed = [*lines, *promos]
    wanted = {m["game_id"] for m in listed}
    players = {league: {i: _name(found[i]) for i in sorted({m["subject_id"] for m in listed if m["sport"] == league}
                                                          & found.keys())} for league, found in names.items()}
    return {"lines": lines, "promos": promos, "games": {i: g for i, g in games.items() if i in wanted},
            "players": players, "missing": missing}


def _kept_option(option: dict) -> dict:
    return {k: option.get(k) for k in OPTION}


def _kept(market: dict) -> dict:
    """What a saved board keeps of a market."""
    return {**{k: market.get(k) for k in MARKET}, "options": [_kept_option(o) for o in market["options"]]}


def _is_promo(market: dict) -> bool:
    """The promos feed lists each promo's ordinary twin too."""
    return any(o.get("line_type") == "line_promotion" for o in market["options"])


def fetch_raw(http: Http) -> bytes:
    """The fresh board as it is saved. Raises FetchError."""
    return json.dumps(fetch(http)).encode()


def _abbreviation(team) -> str:
    """A game's team: an object in some leagues, its abbreviation alone in others."""
    return (team.get("team") if isinstance(team, dict) else team) or ""


def _playable(option: dict, line_type: str) -> bool:
    return (option.get("status") == "active" and option.get("game_status") == "pre_game"
            and option.get("line_type") == line_type and option.get("outcome") in ("over", "under")
            and bool(number(option.get("payout_multiplier"))) and number(option.get("outcome_value")) is not None)


def _game(payload: dict, market: dict, cfg: Config, sport: str) -> tuple[dict | None, datetime | None, frozenset[str]]:
    """(game, start, teams) of a market: no start when the game picker doesn't have its game."""
    game = payload["games"].get(market["game_id"])
    if game is None or not game["start_time"]:
        return None, None, frozenset()
    teams = frozenset(filter(None, (cfg.resolve_team(sport, a) for a in game["teams"])))
    return game, datetime.fromtimestamp(game["start_time"] / 1000, timezone.utc), teams


def parse(
    payload: dict, cfg: Config, sports: list[str], now: datetime, hours: float
) -> tuple[list[PlatformLine], list[PromoLeg]]:
    """Upcoming player lines and promo legs in `sports`, of the leagues Sleeper is read for."""
    lines = []
    for market in payload["lines"]:
        sport = LEAGUES.get(market["sport"])
        if sport not in sports or market.get("status") != "active":
            continue
        options = [o for o in market["options"] if _playable(o, "normal")]
        if not options:
            continue
        game, start, teams = _game(payload, market, cfg, sport)
        unpriced = ""
        if game is None:
            unpriced = "no start time"
            teams = frozenset(filter(None, [cfg.resolve_team(sport, options[0].get("subject_team") or "")]))
        elif game["status"] != "pre_game" or not in_window(start, now, hours):
            continue
        elif len(teams) != 2:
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
    return lines, _promo_legs(payload, cfg, sports, now, hours)


def _promo_legs(payload: dict, cfg: Config, sports: list[str], now: datetime, hours: float) -> list[PromoLeg]:
    legs = []
    for market in payload.get("promos") or []:  # none in a board saved before they were read
        sport = LEAGUES.get(market["sport"])
        if sport not in sports or market.get("status") != "active" or not (market.get("wager_type") and market.get("options")):
            continue
        game, start, teams = _game(payload, market, cfg, sport)
        player = payload["players"].get(market["sport"], {}).get(market["subject_id"])
        stat = cfg.platform_stat("sleeper", sport, market["wager_type"])
        if game is None or game["status"] != "pre_game" or not in_window(start, now, hours):
            continue
        if len(teams) != 2 or player is None or stat is None:
            continue
        legs += [PromoLeg(sport, teams, player, stat, float(o["outcome_value"]), "over", PROMO_TYPES[o["promotion_type"]],
                          platform="sleeper", multiplier=float(o["payout_multiplier"]))
                 for o in market["options"]
                 if _playable(o, "line_promotion") and o["outcome"] == "over" and o.get("promotion_type") in PROMO_TYPES]
    return legs
