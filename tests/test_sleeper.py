import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ppopt.matching import Config
from ppopt.sources import sleeper
from ppopt.sources.http import FetchError, Http

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 23, 19, 0, tzinfo=timezone.utc)  # five hours before the fixture's NBA game
DET_ATL = "1393724036168548352"


def load(name):
    return json.loads((FIX / f"sleeper_{name}.json").read_text())


@pytest.fixture(scope="module")
def cfg():
    return Config.load(ROOT)


class Feed:
    """Sleeper's API as `Http` reaches it: what each path answers, and what was asked for."""

    def __init__(self, **changed):
        self.answers = {"lines/available": (200, load("lines")), "lines_game_picker": (200, load("games")),
                        "players/nba": (200, load("players_nba")), **changed}
        self.asked = []

    def __call__(self, url):
        self.asked.append(url)
        status, body = next((a for path, a in self.answers.items() if path in url), (404, None))
        return status, body if isinstance(body, bytes) else json.dumps(body).encode()

    def count(self, path):
        return sum(path in url for url in self.asked)


def http(tmp_path, feed, **kw):
    return Http(tmp_path, fetch=feed, sleep=lambda s: None, **kw)


def board(tmp_path, feed=None):
    return sleeper.fetch(http(tmp_path, feed or Feed()))


def parsed(payload, cfg, sports=("NBA", "NHL"), now=NOW, hours=24):
    lines, promos = sleeper.parse(payload, cfg, list(sports), now, hours)
    assert promos == []  # its promos are a feed of their own, not read yet
    return lines


def find(lines, player, raw_stat):
    [line] = [l for l in lines if (l.player, l.raw_stat) == (player, raw_stat)]
    return line


def test_a_line_carries_its_player_game_and_a_multiplier_for_each_side(tmp_path, cfg):
    line = find(parsed(board(tmp_path), cfg), "John Collins", "Points")
    assert (line.platform, line.sport, line.teams, line.stat, line.line) == (
        "sleeper", "NBA", frozenset({"DET", "ATL"}), "points", 16.5)
    assert line.multipliers == {"over": 1.87, "under": 1.70}
    assert line.sides == ("over", "under")
    assert line.start_time == datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc)


def test_only_the_leagues_whose_feed_matches_the_app_are_read(tmp_path, cfg):
    feed = Feed()
    assert {l.sport for l in parsed(board(tmp_path, feed), cfg, sports=("NFL", "NBA", "NHL", "MLB"))} == {"NBA"}
    assert feed.count("players/nfl") == 0


def test_a_market_offering_one_side_only_can_be_played_on_that_side_only(tmp_path, cfg):
    [line] = [l for l in parsed(board(tmp_path), cfg) if l.raw_stat == "Double Double"]
    assert (line.sides, line.multipliers, line.stat) == (("over",), {"over": 4.90}, None)


def test_a_suspended_side_is_not_offered(tmp_path, cfg):
    payload = board(tmp_path)
    payload["lines"][0]["options"][0]["status"] = "suspended"
    assert find(parsed(payload, cfg), "John Collins", "Points").sides == ("under",)


@pytest.mark.parametrize("change", [
    lambda market: market.update(status="suspended"),
    lambda market: [o.update(game_status="in_game") for o in market["options"]],
    lambda market: [o.update(line_type="line_promotion") for o in market["options"]],
])
def test_markets_that_cannot_be_played_as_ordinary_picks_are_dropped(tmp_path, cfg, change):
    payload = board(tmp_path)
    change(payload["lines"][0])
    assert not [l for l in parsed(payload, cfg) if (l.player, l.raw_stat) == ("John Collins", "Points")]


@pytest.mark.parametrize("now, hours", [
    (NOW, 4),  # starts in five hours
    (datetime(2026, 12, 24, 0, 1, tzinfo=timezone.utc), 24),  # started a minute ago
])
def test_games_outside_the_window_are_left_out(tmp_path, cfg, now, hours):
    assert parsed(board(tmp_path), cfg, now=now, hours=hours) == []


def test_a_game_missing_from_the_game_picker_is_listed_as_having_no_start_time(tmp_path, cfg):
    games = [g for g in load("games") if g["game_id"] != DET_ATL]
    lines = parsed(board(tmp_path, Feed(lines_game_picker=(200, games))), cfg)
    assert lines and {l.unpriced for l in lines} == {"no start time"}


def test_nhl_stats_are_named_as_the_sportsbooks_stats(tmp_path, cfg):
    def market(wager, value):
        option = {"status": "active", "game_status": "pre_game", "line_type": "normal", "outcome_value": value,
                  "subject_team": "ANA"}
        return {"status": "active", "sport": "nhl", "subject_id": "7", "game_id": "g", "wager_type": wager,
                "options": [{**option, "outcome": "over", "payout_multiplier": "1.78"},
                            {**option, "outcome": "under", "payout_multiplier": "1.78"}]}

    game = {"sport": "nhl", "game_id": "g", "status": "pre_game", "start_time": 1798070400000,
            "metadata": {"home_team": {"team": "ANA"}, "away_team": {"team": "VGK"}}}
    feed = Feed(**{"lines/available": (200, [market("shots", 2.5), market("assists", 0.5), market("points", 0.5)]),
                   "lines_game_picker": (200, [game]),
                   "players/nhl": (200, {"7": {"first_name": "A", "last_name": "Skater", "full_name": "A Skater"}})})
    lines = parsed(board(tmp_path, feed), cfg)
    assert [(l.player, l.stat, l.teams) for l in lines] == [
        ("A Skater", stat, frozenset({"ANA", "VGK"})) for stat in ("shots_on_goal", "assists", "points")]
    assert feed.count("players/nba") == 0  # nothing on the board needs them


def test_a_player_the_names_do_not_have_is_still_listed(tmp_path, cfg):
    names = {k: v for k, v in load("players_nba").items() if k != "1809"}
    lines = parsed(board(tmp_path, Feed(**{"players/nba": (200, names)})), cfg)
    assert find(lines, "Unknown player 1809", "Points").unpriced == "unknown player"


# --- reading the feed ---------------------------------------------------------------------------

def test_player_names_are_kept_for_a_day_while_the_board_is_always_fresh(tmp_path):
    feed = Feed()
    for _ in range(2):
        sleeper.fetch(http(tmp_path, feed, use_cache=False))  # "fresh odds" are no reason to fetch names again
    assert (feed.count("lines/available"), feed.count("lines_game_picker"), feed.count("players/nba")) == (2, 2, 1)


def test_day_old_names_are_fetched_again_and_kept_ones_used_if_that_fails(tmp_path):
    import os
    import time

    def age_names():
        for f in (tmp_path / "kept").iterdir():
            os.utime(f, (time.time() - 90_000,) * 2)

    first = board(tmp_path)
    age_names()
    feed = Feed()
    board(tmp_path, feed)
    assert feed.count("players/nba") == 1
    age_names()
    assert board(tmp_path, Feed(**{"players/nba": (500, None)}))["players"] == first["players"]


@pytest.mark.parametrize("path", ["lines/available", "lines_game_picker", "players/nba"])
def test_a_refusal_ends_the_fetch_and_is_never_retried(tmp_path, path):
    feed = Feed(**{path: (403, b"blocked")})
    with pytest.raises(FetchError, match="refused: HTTP 403"):
        board(tmp_path, feed)
    assert feed.count(path) == 1 and path in feed.asked[-1]


@pytest.mark.parametrize("body", [{"error": "no"}, b"<html>checking your browser</html>"])
def test_anything_but_a_list_of_markets_is_a_failed_fetch(tmp_path, body):
    with pytest.raises(FetchError):
        board(tmp_path, Feed(**{"lines/available": (200, body)}))


@pytest.mark.parametrize("change", [{"options": None}, {"options": [None]}, {"game_id": [1]}])
def test_a_feed_that_changed_shape_is_a_failed_fetch(tmp_path, change):
    lines = load("lines")
    nba = next(m for m in lines if m["sport"] == "nba")
    nba.update(change)
    with pytest.raises(FetchError, match="changed shape"):
        board(tmp_path, Feed(**{"lines/available": (200, lines)}))


@pytest.mark.parametrize("bad", [None, {}, {"error": "try later"}])
def test_a_bad_answer_for_names_is_never_kept_and_the_old_ones_are_used(tmp_path, bad):
    import os
    import time

    first = board(tmp_path)
    for f in (tmp_path / "kept").iterdir():
        os.utime(f, (time.time() - 90_000,) * 2)
    assert board(tmp_path, Feed(**{"players/nba": (200, bad)}))["players"] == first["players"]
    healthy = Feed()
    board(tmp_path, healthy)
    assert healthy.count("players/nba") == 1  # the bad answer didn't count as today's


@pytest.mark.parametrize("change", [{"payout_multiplier": None}, {"payout_multiplier": "soon"}, {"outcome_value": None}])
def test_a_side_without_a_usable_number_is_not_offered(tmp_path, cfg, change):
    payload = board(tmp_path)
    whole = parsed(payload, cfg)
    target = next(m for m in payload["lines"] if m["sport"] == "nba" and len(m["options"]) == 2)
    side = target["options"][0]["outcome"]
    target["options"][0].update(change)
    lines = parsed(payload, cfg)
    assert len(lines) == len(whole)
    assert sum(l.sides != w.sides for l, w in zip(lines, whole)) == 1
    [changed] = [l for l, w in zip(lines, whole) if l.sides != w.sides]
    assert side not in changed.sides


def test_a_dropped_connection_is_a_failed_fetch(tmp_path):
    def down(url):
        raise OSError("connection reset")

    with pytest.raises(FetchError, match="connection reset"):
        board(tmp_path, down)


def test_a_saved_board_reads_back_whole_and_anything_else_is_refused(tmp_path):
    payload = board(tmp_path)
    assert sleeper.read_feed(json.dumps(payload).encode()) == payload
    assert sleeper.count(payload) == len(payload["lines"]) == 8
    for raw in (b"nope", b"[]", b'{"data": []}'):
        with pytest.raises(FetchError, match="not a Sleeper board"):
            sleeper.read_feed(raw)


# --- promos -------------------------------------------------------------------------------------

def _promo(kind="over_boost", over="2.05", under="1.70", value=24.5, **market):
    """A promo as /lines/promos lists it, for John Collins' points (tests/fixtures/sleeper_promos.json has NFL's)."""
    [base] = [m for m in load("lines") if (m["subject_id"], m["wager_type"]) == COLLINS_POINTS]
    options = [{**o, "outcome_value": value, "payout_multiplier": {"over": over, "under": under}[o["outcome"]],
                "line_type": "line_promotion", "metadata": {"promotion": "true", "promotion_type": kind}}
               for o in base["options"]]
    return {**base, "line_type": "line_promotion", "options": options, **market}


COLLINS_POINTS = next((m["subject_id"], m["wager_type"]) for m in load("lines")
                      if m["sport"] == "nba" and m["options"][0]["outcome_value"] == 16.5)


def _with_promos(tmp_path, cfg, answer):
    payload = board(tmp_path, Feed(**{"lines/promos": answer}))
    return payload, sleeper.parse(payload, cfg, ["NBA", "NHL"], NOW, 24)[1]


@pytest.mark.parametrize("kind, value, over, name", [("line_discount", 0.5, "1.78", "free pick"),
                                                     ("over_boost", 16.5, "2.05", "boosted pick")])
def test_a_promo_line_is_a_promo_leg_on_its_over_only(tmp_path, cfg, kind, value, over, name):
    ordinary = next(m for m in load("lines") if m["sport"] == "nba")  # each promo is listed beside its ordinary twin
    _, promos = _with_promos(tmp_path, cfg, (200, [_promo(kind, over=over, value=value), ordinary]))
    [leg] = promos
    assert (leg.player, leg.stat, leg.side, leg.line, leg.multiplier, leg.platform, leg.promo_type) == (
        "John Collins", "points", "over", value, float(over), "sleeper", name)
    assert leg.teams == frozenset({"DET", "ATL"})


def test_promos_that_cannot_be_played_or_are_not_understood_are_left_out(tmp_path, cfg):
    off = _promo()
    off["options"][0]["status"] = "suspended"
    answer = [off, _promo("mystery"), _promo(status="suspended"), _promo(game_id="nosuch"), _promo(over=None)]
    assert _with_promos(tmp_path, cfg, (200, answer))[1] == []


def test_only_the_leagues_read_have_their_promos_read(tmp_path, cfg):
    nfl = json.loads((FIX / "sleeper_promos.json").read_text())
    payload, promos = _with_promos(tmp_path, cfg, (200, nfl))
    assert promos == [] and payload["promos"] == []


@pytest.mark.parametrize("status", [403, 500])
def test_a_board_without_its_promos_is_still_a_board(tmp_path, cfg, status):
    payload, promos = _with_promos(tmp_path, cfg, (status, []))
    assert payload["lines"] and promos == [] and str(status) in payload["missing"]["promos"]


def test_a_board_saved_before_promos_were_read_still_works(tmp_path, cfg):
    payload = board(tmp_path)
    payload.pop("promos"), payload.pop("missing", None)
    assert parsed(payload, cfg)


def test_a_malformed_promo_costs_only_itself(tmp_path, cfg):
    payload, _ = _with_promos(tmp_path, cfg, (200, [_promo()]))
    good = payload["promos"][0]
    payload["promos"] = [good, {**good, "wager_type": None}, {**good, "options": None}]
    lines, promos = sleeper.parse(payload, cfg, ["NBA"], NOW, 24)
    assert lines and len(promos) == 1
    assert sleeper.parse({**payload, "promos": None}, cfg, ["NBA"], NOW, 24)[1] == []
