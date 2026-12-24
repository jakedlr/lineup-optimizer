"""Underdog's public lines, read from what its feed answered on 2026-12-23, cut down to a few props."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ppopt.matching import Config
from ppopt.sources import underdog
from ppopt.sources.http import FetchError, Http

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)
EMPTY = {"over_under_lines": [], "appearances": [], "players": [], "games": []}


def load(league):
    return json.loads((FIX / f"underdog_lines_{league.lower()}.json").read_text())


@pytest.fixture(scope="module")
def cfg():
    return Config.load(ROOT)


class Feed:
    """Underdog's API as `Http` reaches it: what each league's request answers, and what was asked for."""

    def __init__(self, **changed):
        self.answers = {"NFL": (200, load("NFL")), "NBA": (200, load("NBA")), "NHL": (200, load("NHL")),
                        "MLB": (200, EMPTY), **changed}
        self.asked = []

    def __call__(self, url):
        league = url.rsplit("=", 1)[1]
        self.asked.append(league)
        status, body = self.answers[league]
        return status, body if isinstance(body, bytes) else json.dumps(body).encode()


def board(tmp_path, feed=None):
    return json.loads(underdog.fetch_raw(Http(tmp_path, fetch=feed or Feed(), sleep=lambda s: None)))


def parsed(payload, cfg, sports=("NFL", "NBA", "NHL", "MLB"), now=NOW, hours=24 * 7):
    lines, promos = underdog.parse(payload, cfg, list(sports), now, hours)
    assert promos == []  # promos are Sprint 16's
    return lines


def nba_with(tmp_path, change):
    """The board after `change(line, answer)` on the first NBA line, Doncic's points."""
    answer = load("NBA")
    change(answer["over_under_lines"][0], answer)
    return board(tmp_path, Feed(NBA=(200, answer)))


def doncic(lines):
    return [l for l in lines if (l.player, l.stat) == ("Luka Doncic", "points")]


def test_a_line_carries_its_player_game_and_a_modifier_for_each_side(tmp_path, cfg):
    [giannis] = [l for l in parsed(board(tmp_path), cfg) if (l.player, l.stat) == ("Giannis Antetokounmpo", "points")]
    assert (giannis.sport, giannis.teams, giannis.line) == ("NBA", frozenset({"CHI", "MIA"}), 27.5)
    assert giannis.multipliers == {"over": 0.91, "under": 1.05} and set(giannis.sides) == {"over", "under"}
    assert giannis.start_time == datetime(2026, 12, 24, 0, 30, tzinfo=timezone.utc)
    assert giannis.platform == "underdog" and not giannis.unpriced


def test_stats_are_named_as_the_sportsbooks_stats(tmp_path, cfg):
    lines = parsed(board(tmp_path), cfg)
    assert {(l.sport, l.stat) for l in lines if l.stat} == {
        ("NBA", "points"), ("NBA", "pts_rebs_asts"), ("NFL", "pass_yards"), ("NFL", "receptions"), ("NFL", "pass_ints"),
        ("NHL", "shots_on_goal"), ("NHL", "goals"), ("NHL", "points"), ("NHL", "assists"), ("NHL", "blocked_shots")}
    assert {l.raw_stat for l in lines if not l.stat} >= {"1Q Points", "Anytime TD"}


def test_only_the_leagues_asked_for_and_the_games_in_the_window(tmp_path, cfg):
    payload = board(tmp_path)
    assert {l.sport for l in parsed(payload, cfg, sports=["NBA"])} == {"NBA"}
    assert {tuple(sorted(l.teams)) for l in parsed(payload, cfg, sports=["NBA"], hours=5)} == {("CHI", "MIA"), ("NOP", "OKC")}
    assert parsed(payload, cfg, now=datetime(2027, 6, 1, tzinfo=timezone.utc)) == []


def test_a_line_offering_higher_only_can_be_played_that_way_only(tmp_path, cfg):
    [zion] = [l for l in parsed(board(tmp_path), cfg) if l.player == "Zion Williamson"]
    assert zion.sides == ("over",) and zion.multipliers == {"over": 1.08}


def test_a_suspended_side_is_not_offered(tmp_path, cfg):
    payload = nba_with(tmp_path, lambda line, _: line["options"][0].update(status="suspended"))
    assert doncic(parsed(payload, cfg))[0].sides == ("under",)


@pytest.mark.parametrize("change", [
    lambda line, _: line["over_under"].update(prediction_market=True),
    lambda line, _: line.update(options=[]),
    lambda line, _: line.update(status="suspended"),
    lambda line, _: line.update(live_event=True),
    lambda line, _: [o.update(payout_multiplier=None) for o in line["options"]],
    lambda line, _: line.update(stat_value=None),
    lambda line, answer: answer["games"][0].update(status="in_progress"),
], ids=["prediction market", "no options", "suspended", "live", "no modifier", "no line", "game under way"])
def test_lines_that_are_not_ordinary_picks_are_dropped(tmp_path, cfg, change):
    assert doncic(parsed(board(tmp_path), cfg))
    assert not doncic(parsed(nba_with(tmp_path, change), cfg))


@pytest.mark.parametrize("change", [
    lambda line, _: line.update(non_discounted_stat_value="34.5", stat_value="20.5"),
    lambda line, _: line["over_under"].update(boost={"title": "Boost"}),
], ids=["discounted", "boosted"])
def test_a_promo_line_is_listed_but_not_priced_as_an_ordinary_one(tmp_path, cfg, change):
    [line] = doncic(parsed(nba_with(tmp_path, change), cfg))
    assert line.unpriced == "promo line"


def test_a_game_whose_teams_are_unknown_is_listed_as_such(tmp_path, cfg):
    payload = nba_with(tmp_path, lambda _, answer: answer["games"][0].update(full_team_names_title="Stars @ Stripes"))
    assert doncic(parsed(payload, cfg))[0].unpriced == "unknown team"


def test_the_saved_board_keeps_only_what_is_used_and_reads_back_whole(tmp_path):
    payload = board(tmp_path)
    raw = json.dumps(payload).encode()
    assert underdog.read_feed(raw) == payload
    assert underdog.count(payload) == sum(len(load(s)["over_under_lines"]) for s in ("NFL", "NBA", "NHL"))
    assert len(raw) < len(json.dumps([load(s) for s in ("NFL", "NBA", "NHL")])) / 4


@pytest.mark.parametrize("raw", [b"nope", b"[]", b'{"data": []}', b'{"lines": [], "games": {}, "players": {}}'])
def test_anything_else_is_refused_as_a_board(raw):
    with pytest.raises(FetchError, match="not an Underdog board"):
        underdog.read_feed(raw)


def test_a_refusal_ends_the_fetch_and_is_never_retried(tmp_path):
    feed = Feed(NBA=(403, b"blocked"))
    with pytest.raises(FetchError, match="refused: HTTP 403"):
        board(tmp_path, feed)
    assert feed.asked[-1] == "NBA" and feed.asked.count("NBA") == 1


@pytest.mark.parametrize("answer", [(500, b""), (404, b""), (200, b"<html>checking your browser</html>"), (200, []),
                                    (200, {"error": "no"}), (200, {**EMPTY, "over_under_lines": [{"options": None}]})])
def test_a_league_that_cannot_be_read_leaves_the_others(tmp_path, cfg, answer):
    payload = board(tmp_path, Feed(NHL=answer))
    assert {l.sport for l in parsed(payload, cfg)} == {"NFL", "NBA"}
    assert list(payload["missing"]) == ["NHL"] and payload["missing"]["NHL"]


def test_a_board_with_no_league_readable_is_a_failed_fetch(tmp_path):
    with pytest.raises(FetchError, match="HTTP 500"):
        board(tmp_path, Feed(**{league: (500, b"") for league in underdog.LEAGUES}))


def test_being_told_to_slow_down_twice_ends_the_fetch(tmp_path):
    feed = Feed(NBA=(429, b""))
    with pytest.raises(FetchError, match="rate-limited"):
        board(tmp_path, feed)
    assert feed.asked[-1] == "NBA"
