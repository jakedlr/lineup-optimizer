"""Underdog Pick'em Champions: its public lines feed, read without an account.

One request per league. Each answer joins lines to appearances to players and games by id; the board keeps the lines
already joined, with only what is used, so a saved one stands alone and is a fraction of the size.
"""

import json
import re
from datetime import datetime

from ..matching import Config
from ..models import PlatformLine, PromoLeg
from .http import FetchError, Http, RateLimited, Refused, ask, feed_shape, in_window, number, parse_time

LINES = "https://api.underdogfantasy.com/v1/over_under_lines?sport_id={league}"
LEAGUES = ("NFL", "NBA", "NHL", "MLB")
LEFT_OUT: dict[str, str] = {}
FEED = "Underdog's public feed"
FEED_PROMOS = None  # its feed marks a promo line, but none has been seen to read
APP_URL = None  # its board is put together from several answers, so there's no page to save by hand

SIDES = {"higher": "over", "lower": "under"}


def read_feed(raw: bytes) -> dict:
    """The board in `raw`, as saved. Raises FetchError if it isn't one."""
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = None
    if not (isinstance(payload, dict) and payload.get("platform") == "underdog"
            and isinstance(payload.get("lines"), list) and isinstance(payload.get("games"), dict)):
        raise FetchError("not an Underdog board")
    return payload


def count(payload: dict) -> int:
    return len(payload["lines"])


def _league(answer: dict, league: str) -> tuple[list[dict], dict[str, dict]]:
    """A league's lines, joined and cut down, and its games by id."""
    appearances = {a["id"]: a for a in answer["appearances"]}
    players = {p["id"]: f"{p.get('first_name') or ''} {p.get('last_name') or ''}".strip() for p in answer["players"]}
    games = {str(g["id"]): {"teams": g.get("full_team_names_title") or "", "start": g["scheduled_at"], "status": g["status"]}
             for g in answer["games"]}
    lines = []
    for line in answer["over_under_lines"]:
        about = line["over_under"]
        stat = about["appearance_stat"]
        appearance = appearances.get(stat["appearance_id"])
        if appearance is None or about.get("prediction_market"):
            continue  # not a player's prop, or not a pick'em one
        lines.append({
            "league": league,
            "game": str(appearance["match_id"]),
            "player": players.get(appearance["player_id"]) or f"Unknown player {appearance['player_id']}",
            "stat": stat["stat"],
            "stat_name": stat.get("display_stat") or stat["stat"],
            "value": line["stat_value"],
            "status": line["status"],
            "live": bool(line.get("live_event")),
            "promo": bool(about.get("boost") or line.get("non_discounted_stat_value")),
            "options": [{"side": SIDES.get(o["choice"]), "modifier": o.get("payout_multiplier"), "status": o["status"]}
                        for o in line["options"]],
        })
    return lines, games


def fetch_raw(http: Http) -> bytes:
    """The fresh board as it is saved. A league that can't be read is left out and named in `missing`. Raises
    FetchError when none can, and at once when Underdog refuses or asks to slow down again (ADR 0005)."""
    board: dict = {"platform": "underdog", "lines": [], "games": {}, "missing": {}}
    for league in LEAGUES:
        try:
            answer = ask(http, LINES.format(league=league), dict)
            with feed_shape():
                lines, games = _league(answer, league)
        except (Refused, RateLimited):
            raise
        except FetchError as e:
            board["missing"][league] = str(e)
            continue
        board["lines"] += lines
        board["games"].update(games)
    if len(board["missing"]) == len(LEAGUES):
        raise FetchError("; ".join(dict.fromkeys(board["missing"].values())))
    return json.dumps(board).encode()


def _teams(cfg: Config, sport: str, title: str) -> frozenset[str]:
    """The teams in "Denver Nuggets @ Los Angeles Lakers"."""
    return frozenset(filter(None, (cfg.resolve_team(sport, t) for t in re.split(r" (?:@|vs\.?) ", title))))


def parse(
    payload: dict, cfg: Config, sports: list[str], now: datetime, hours: float
) -> tuple[list[PlatformLine], list[PromoLeg]]:
    """Upcoming player lines in `sports`. A discounted or boosted line is listed unpriced: promos aren't read yet."""
    lines = []
    games = {gid: (parse_time(g["start"]) if g["start"] else None, g) for gid, g in payload["games"].items()}
    teams: dict[tuple[str, str], frozenset[str]] = {}
    for line in payload["lines"]:
        sport, value = line["league"], number(line["value"])
        if sport not in sports or line["status"] != "active" or line["live"] or value is None:
            continue
        modifiers = {o["side"]: m for o in line["options"]
                     if o["side"] and o["status"] == "active" and (m := number(o["modifier"]))}
        start, game = games.get(line["game"], (None, None))
        if not modifiers or start is None or game["status"] != "scheduled" or not in_window(start, now, hours):
            continue
        if (sport, line["game"]) not in teams:
            teams[sport, line["game"]] = _teams(cfg, sport, game["teams"])
        playing = teams[sport, line["game"]]
        lines.append(PlatformLine(
            sport=sport,
            teams=playing,
            player=line["player"],
            stat=cfg.platform_stat("underdog", sport, line["stat"]),
            line=value,
            raw_stat=line["stat_name"],
            sides=tuple(modifiers),
            multipliers=modifiers,
            start_time=start,
            platform="underdog",
            unpriced="unknown team" if len(playing) != 2 else "promo line" if line["promo"] else "",
        ))
    return lines, []
