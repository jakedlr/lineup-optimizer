"""One run over several platforms: the odds asked for once, and each platform succeeding or failing alone."""

import json
from datetime import datetime, timezone

import pytest

from ppopt import cli
from ppopt.models import BookMarket
from tests.test_cli import ROOT, markets as pp_markets, pp_payload
from tests.test_cli import NOW as PP_NOW
from tests.test_config_override import root_with_overrides

NOW = PP_NOW
START = int(datetime(2026, 10, 22, 23, 0, tzinfo=timezone.utc).timestamp() * 1000)
DET_ATL, BOS_NYK = frozenset({"DET", "ATL"}), frozenset({"BOS", "NYK"})


def sleeper_payload():
    """Three players in two NBA games starting four hours after NOW, and an unmapped stat."""
    def market(player, game, wager, value, over, under):
        option = {"status": "active", "game_status": "pre_game", "line_type": "normal", "outcome_value": value,
                  "subject_team": "DET"}
        return {"sport": "nba", "subject_id": player, "game_id": game, "wager_type": wager, "status": "active",
                "options": [{**option, "outcome": side, "payout_multiplier": m}
                            for side, m in (("over", over), ("under", under)) if m]}

    return {
        "lines": [market("1", "g1", "points", 16.5, "2.30", "1.63"), market("2", "g1", "rebounds", 7.5, "1.78", "1.78"),
                  market("3", "g2", "points", 20.5, "1.90", "1.68"), market("3", "g2", "double_double", 0.5, "4.90", None)],
        "games": {"g1": {"status": "pre_game", "start_time": START, "teams": ["DET", "ATL"]},
                  "g2": {"status": "pre_game", "start_time": START, "teams": ["BOS", "NYK"]}},
        "players": {"nba": {"1": "Dee Troit", "2": "At Lanta", "3": "Bo Ston"}},
    }


def underdog_payload():
    """The same two games on Underdog, each side with its modifier."""
    def line(game, player, stat, value, higher, lower):
        return {"league": "NBA", "game": game, "player": player, "stat": stat, "stat_name": stat.title(), "value": value,
                "status": "active", "live": False, "promo": False,
                "options": [{"side": side, "modifier": m, "status": "active"}
                            for side, m in (("over", higher), ("under", lower))]}

    start = "2026-10-22T23:00:00Z"
    return {
        "platform": "underdog",
        "lines": [line("1", "Dee Troit", "points", "16.5", "1.3", "0.9"), line("1", "At Lanta", "rebounds", "7.5", "1.0", "1.0"),
                  line("2", "Bo Ston", "points", "20.5", "1.08", "0.89"), line("2", "Bo Ston", "fantasy_points", "40.5", "1.0", "1.0")],
        "games": {"1": {"teams": "Detroit Pistons @ Atlanta Hawks", "start": start, "status": "scheduled"},
                  "2": {"teams": "Boston Celtics @ New York Knicks", "start": start, "status": "scheduled"}},
    }


def sleeper_markets():
    return [
        BookMarket("draftkings", "NBA", DET_ATL, "Dee Troit", "points", 16.5, 127.27, -127.27),  # over 44%
        BookMarket("draftkings", "NBA", DET_ATL, "At Lanta", "rebounds", 7.5, -110, -110),
        BookMarket("fanduel", "NBA", BOS_NYK, "Bo Ston", "points", 20.5, -110, -110),
    ]


def price(boards, argv=(), collect=None, now=NOW, promos=None):
    args = cli.parse_args(["--platform", "prizepicks", "--platform", "sleeper", *argv])
    args.promos = promos
    return cli.report_for(args, ROOT, boards, http=None, now=now,
                          collect=collect or (lambda *a: ([*pp_markets(), *sleeper_markets()], [])))


def boards(**changed):
    return {"prizepicks": cli.Board(pp_payload()), "sleeper": cli.Board(sleeper_payload()), **changed}


def entry(report, platform):
    [found] = [p for p in report["platforms"] if p["id"] == platform]
    return found


def test_one_run_prices_every_platform_and_asks_for_odds_once():
    asked = []

    def collect(http, cfg, books, sports, now, hours, needs):
        asked.append(needs)
        return [*pp_markets(), *sleeper_markets()], []

    report = price(boards(), collect=collect)
    assert [(p["id"], p["name"], p["status"]) for p in report["platforms"]] == [
        ("prizepicks", "PrizePicks", "ok"), ("sleeper", "Sleeper", "ok")]
    [needs] = asked
    assert needs[("NBA", DET_ATL)] == {"points", "rebounds"} and needs[("NBA", BOS_NYK)] == {"points"}
    assert any(sport == "NFL" for sport, _ in needs)
    assert report["settings"]["platforms"] == ["prizepicks", "sleeper"]


def test_a_sleeper_leg_shows_what_it_pays_and_its_edge_over_its_own_break_even():
    sleeper = entry(price(boards(), ["--ref-slip", "power3"]), "sleeper")
    [leg] = [l for l in sleeper["legs"] if l["player"] == "Dee Troit"]
    assert (leg["side"], leg["multiplier"]) == ("over", 2.30)
    # A 3-pick Max pays 1.08 over the product, so a pick must be worth 0.9747: 42.4% at 2.30.
    assert leg["edge"] == pytest.approx(0.44 - 0.4238, abs=1e-3)
    assert sleeper["ref_slip"]["name"] == "Max" and sleeper["ref_slip"]["type"] == "power"


def test_sleepers_slips_use_its_own_names_and_payouts():
    [slip] = entry(price(boards()), "sleeper")["slips"]  # two games: only a 2-pick fits
    assert (slip["type"], slip["name"], slip["size"]) == ("power", "Max", 2)
    assert {l["player"] for l in slip["legs"]} == {"Dee Troit", "Bo Ston"}
    assert slip["ev"] == pytest.approx(10 * (0.44 * 2.30 * 0.5 * 1.90 - 1), abs=0.01)


def test_a_failed_sleeper_board_leaves_prizepicks_entry_untouched():
    alone = entry(price(boards()), "prizepicks")
    report = price(boards(sleeper=cli.Board(failed="couldn't fetch the board: HTTP 503")))
    assert entry(report, "prizepicks") == alone
    failed = entry(report, "sleeper")
    assert (failed["status"], failed["reason"]) == ("failed", "couldn't fetch the board: HTTP 503")
    assert failed["legs"] == failed["slips"] == [] and failed["ref_slip"] is None


def test_a_failed_prizepicks_board_leaves_sleepers_entry_untouched():
    alone = entry(price(boards()), "sleeper")
    report = price(boards(prizepicks=cli.Board(failed="HTTP 503")))
    assert entry(report, "sleeper") == alone and entry(report, "prizepicks")["status"] == "failed"


def test_a_board_that_cannot_be_read_fails_alone():
    broken = sleeper_payload()
    del broken["lines"][0]["options"]
    report = price(boards(sleeper=cli.Board(broken)))
    assert entry(report, "prizepicks")["status"] == "ok"
    assert entry(report, "sleeper")["status"] == "failed" and "couldn't be read" in entry(report, "sleeper")["reason"]


def test_a_run_fails_when_every_platform_did_saying_why_for_each():
    failing = {"prizepicks": cli.Board(failed="HTTP 503"), "sleeper": cli.Board(failed="HTTP 500")}
    with pytest.raises(cli.UserError, match="PrizePicks: HTTP 503.*Sleeper: HTTP 500"):
        price(failing)


def test_a_platform_with_no_games_in_the_window_has_nothing_priced():
    empty = {**sleeper_payload(), "games": {g: {**game, "start_time": START + 90 * 3_600_000}
                                            for g, game in sleeper_payload()["games"].items()}}
    report = price(boards(sleeper=cli.Board(empty)))
    assert entry(report, "sleeper")["status"] == "nothing_priced"
    assert "no Sleeper games start in the next 24 hours in NBA, NHL" in entry(report, "sleeper")["reason"]


def test_a_platform_none_of_whose_lines_match_a_sportsbook_has_nothing_priced():
    report = price(boards(), collect=lambda *a: (pp_markets(), []))
    sleeper = entry(report, "sleeper")
    assert sleeper["status"] == "nothing_priced" and "none of its 4 lines" in sleeper["reason"]
    assert sleeper["unmatched"] == {"no book market": 3, "unmapped stat": 1}


def test_leagues_sleeper_is_not_read_for_are_named_with_the_reason():
    report = price(boards())
    assert set(entry(report, "sleeper")["left_out"]) == {"NFL", "MLB"}
    assert "doesn't match the app" in entry(report, "sleeper")["left_out"]["NFL"]
    assert entry(report, "prizepicks")["left_out"] == {}
    assert entry(price(boards(), ["--sports", "NBA"]), "sleeper")["left_out"] == {}


def test_a_boards_own_warnings_stay_with_its_platform():
    report = price(boards(sleeper=cli.Board(sleeper_payload(), warnings=["used the saved board"])),
                   collect=lambda *a: ([*pp_markets(), *sleeper_markets()], ["fanduel unavailable"]))
    assert entry(report, "sleeper")["warnings"] == ["used the saved board"]
    assert report["warnings"] == ["fanduel unavailable"]


def test_a_reference_slip_only_one_platform_offers_leaves_the_other_its_own():
    report = price(boards(), ["--ref-slip", "power7"])
    assert entry(report, "sleeper")["ref_slip"]["size"] == 7
    own = entry(price(boards()), "prizepicks")["ref_slip"]
    assert entry(report, "prizepicks")["ref_slip"] == own


# --- the command line ---------------------------------------------------------------------------

def test_prizepicks_alone_is_the_default():
    assert cli.parse_args([]).platforms == ["prizepicks"]
    assert cli.parse_args(["--platform", "sleeper"]).platforms == ["sleeper"]


@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "collect_markets", lambda *a, **k: ([*pp_markets(), *sleeper_markets()], []))
    monkeypatch.setattr(cli, "utcnow", lambda: NOW)
    (tmp_path / "pp.json").write_text(json.dumps(pp_payload()))
    (tmp_path / "sleeper.json").write_text(json.dumps(sleeper_payload()))
    return tmp_path


def test_saved_boards_are_named_by_platform(saved, capsys):
    assert cli.main(["--platform", "prizepicks", "--platform", "sleeper", "--pp-file", str(saved / "pp.json"),
                     "--board", f"sleeper={saved / 'sleeper.json'}"], root=ROOT) == 0
    out = capsys.readouterr().out
    assert out.index("PRIZEPICKS") < out.index("Drake Maye") < out.index("SLEEPER") < out.index("Dee Troit")
    assert "Max 2: EV" in out and "2.30x" in out
    assert "NFL left out: its public NFL feed doesn't match the app" in out


def test_one_failing_platform_is_reported_beside_the_other(saved, capsys, monkeypatch):
    from ppopt.sources.http import FetchError

    def refused(http):
        raise FetchError("refused: HTTP 403")

    monkeypatch.setattr(cli.sleeper, "fetch_raw", refused)
    assert cli.main(["--platform", "prizepicks", "--platform", "sleeper", "--pp-file", str(saved / "pp.json")],
                    root=ROOT) == 0
    out = capsys.readouterr().out
    assert "Drake Maye" in out and "refused: HTTP 403" in out


@pytest.mark.parametrize("argv, problem", [
    (["--platform", "prizepicks", "--platform", "sleeper", "--boost", "1.4"], "one platform"),
    (["--board", "sleeper=x.json"], "--platform sleeper"),
    (["--board", "nonsense"], "PLATFORM=PATH"),
    (["--platform", "nosuch"], "nosuch"),
    (["--platform", "sleeper", "--board", "sleeper=missing.json"], "missing.json not found"),
])
def test_unusable_platform_options_say_what_is_wrong(argv, problem, capsys):
    try:
        assert cli.main(argv, root=ROOT) == 2
    except SystemExit as e:
        assert e.code == 2
    assert problem in capsys.readouterr().err


BAD_PROMO = {"prizepicks": {"promo_legs": [["NFL", "CHI vs NE", "Nobody Known", "Over 215.5 Pass Yards"]]}}


def test_a_promo_leg_that_cannot_be_priced_fails_its_own_platform_only():
    report = price(boards(), promos=BAD_PROMO)
    assert entry(report, "prizepicks")["status"] == "failed"
    assert "Nobody Known" in entry(report, "prizepicks")["reason"]
    assert entry(report, "sleeper")["status"] == "ok" and entry(report, "sleeper")["legs"]


def test_a_promo_leg_that_cannot_be_priced_fails_the_run_when_nothing_else_was_priced():
    with pytest.raises(cli.UserError, match="Nobody Known.*HTTP 500"):
        price(boards(sleeper=cli.Board(failed="HTTP 500")), promos=BAD_PROMO)


def test_a_slip_whose_payout_is_capped_is_said_to_be():
    payload = sleeper_payload()
    for market in payload["lines"]:
        for option in market["options"]:
            option["payout_multiplier"] = "40"
    entry_ = entry(price(boards(sleeper=cli.Board(payload))), "sleeper")
    assert "Max 2 pays at most 1000x the stake, which its EV counts" in entry_["warnings"]
    assert not any("at most" in w for w in entry(price(boards()), "sleeper")["warnings"])


@pytest.mark.parametrize("argv, problem", [
    (["--ref-slip", "power7"], "power7 isn't a slip on PrizePicks"),
    (["--size", "7"], "PrizePicks has no slip of 7 picks"),
    (["--platform", "sleeper", "--type", "flex", "--size", "2"], "Sleeper has no flex of 2 picks"),
    (["--platform", "sleeper", "--payouts", "mine.json"], "PrizePicks isn't in the run"),
])
def test_the_command_line_refuses_a_slip_no_chosen_platform_offers(argv, problem):
    with pytest.raises(cli.UserError, match=problem):
        cli.load_boards(cli.parse_args(argv), ROOT, http=None)


def underdog_alone(root=ROOT):
    args = cli.parse_args(["--platform", "underdog"])
    return cli.report_for(args, root, {"underdog": cli.Board(underdog_payload())}, None, NOW,
                          collect=lambda *a: (sleeper_markets(), []))


def test_underdogs_part_is_estimated_and_counts_its_payout_factor():
    found = entry(underdog_alone(), "underdog")
    assert (found["status"], found["estimated"], found["payout_factor"]) == ("ok", True, 0.95)
    assert entry(price(boards()), "sleeper")["estimated"] is False
    [slip] = [s for s in found["slips"] if s["size"] == 2]
    assert slip["name"] == "Standard"
    a, b = slip["legs"]
    assert slip["ev_pct"] == pytest.approx(0.95 * 3.5 * a["prob"] * a["multiplier"] * b["prob"] * b["multiplier"] - 1)


def test_an_edited_payout_factor_is_used_and_a_bad_one_is_named(tmp_path):
    raw = json.loads((ROOT / "underdog_payouts.json").read_text())
    root = root_with_overrides(tmp_path, underdog_payouts={**raw, "payout_factor": 1.0})
    better, usual = (entry(underdog_alone(r), "underdog") for r in (root, ROOT))
    assert better["payout_factor"] == 1.0 and better["slips"][0]["ev_pct"] > usual["slips"][0]["ev_pct"]
    (root / "config" / "underdog_payouts.json").write_text(json.dumps({**raw, "payout_factor": "most"}))
    with pytest.raises(cli.UserError, match="underdog_payouts.json can't be used: payout_factor needs a number above 0"):
        underdog_alone(root)


def test_the_command_line_says_underdog_is_estimated():
    text = cli.format_report(underdog_alone(), 25, False)
    assert "=== UNDERDOG | estimated" in text
    assert "Estimated: Underdog pays winners from a shared pool; EV counts 95% of the payout it shows" in text


def test_underdogs_legs_are_ranked_and_split_by_the_same_break_even():
    args = cli.parse_args(["--platform", "underdog", "--ref-slip", "flex3"])
    payload = underdog_payload()
    payload["lines"][0]["options"] = [{"side": "over", "modifier": "1.24", "status": "active"}]  # 44%: worth 0.5456
    payload["lines"][1]["options"] = [{"side": "over", "modifier": "1.092", "status": "active"}]  # 50%: worth 0.546
    legs = entry(cli.report_for(args, ROOT, {"underdog": cli.Board(payload)}, None, NOW,
                                collect=lambda *a: (sleeper_markets(), [])), "underdog")["legs"]
    assert legs[0]["player"] == "Dee Troit"  # worth a hair less, but it's likelier to miss, and a miss still pays
    clears = [leg["edge"] >= 0 for leg in legs]
    assert clears == sorted(clears, reverse=True)


def test_a_bug_in_pricing_one_platform_leaves_the_others_priced(monkeypatch):
    run = cli.run

    def broken(args, root, payload, markets, now, parsed, platform):
        if platform.id == "sleeper":
            raise ZeroDivisionError("oops")
        return run(args, root, payload, markets, now, parsed, platform)

    monkeypatch.setattr(cli, "run", broken)
    report = price(boards())
    assert entry(report, "prizepicks")["status"] == "ok"
    assert entry(report, "sleeper")["status"] == "failed" and "ZeroDivisionError" in entry(report, "sleeper")["reason"]


def test_an_older_stats_file_without_a_platforms_stats_is_named(tmp_path):
    stats = json.loads((ROOT / "stats.json").read_text())
    for league in stats.values():
        if isinstance(league, dict):
            league.pop("underdog", None)
    [warning] = entry(price_underdog_and_prizepicks(root_with_overrides(tmp_path, stats=stats)), "underdog")["warnings"]
    assert "stats.json has no Underdog stats" in warning
    assert entry(price_underdog_and_prizepicks(ROOT), "underdog")["warnings"] == []


def price_underdog_and_prizepicks(root):
    args = cli.parse_args(["--platform", "prizepicks", "--platform", "underdog"])
    found = {"prizepicks": cli.Board(pp_payload()), "underdog": cli.Board(underdog_payload())}
    return cli.report_for(args, root, found, None, NOW, collect=lambda *a: ([*pp_markets(), *sleeper_markets()], []))


def test_a_league_missing_from_the_board_is_said_only_when_asked_for():
    board = cli.Board({**underdog_payload(), "missing": {"MLB": "HTTP 500", "NBA": "HTTP 502"}})
    args = cli.parse_args(["--platform", "underdog", "--sports", "NBA,NFL"])
    report = cli.report_for(args, ROOT, {"underdog": board}, None, NOW, collect=lambda *a: (sleeper_markets(), []))
    assert entry(report, "underdog")["warnings"] == ["Underdog's NBA lines couldn't be fetched (HTTP 502)"]
    assert entry(report, "underdog")["missing"] == ["NBA"]


# --- promos -------------------------------------------------------------------------------------

def sleeper_alone(argv, payload=None):
    args = cli.parse_args(["--platform", "sleeper", *argv])
    return cli.report_for(args, ROOT, {"sleeper": cli.Board(payload or sleeper_payload())}, http=None, now=NOW,
                          collect=lambda *a: (sleeper_markets(), []))


def test_promo_flags_price_the_one_platform_named():
    report = sleeper_alone(["--boost", "1.25"])
    assert entry(report, "sleeper")["promo"] == "boost 1.25x"
    out = cli.format_report(report, top=5, verbose=False)
    assert "SLEEPER | boost 1.25x" in out and "Rule not confirmed" in out and "Paid as credit" in out


@pytest.mark.parametrize("pick, multiplier", [("Over 0.5 Points @2.1", 2.1), ("Over 0.5 Points", 1.78)])
def test_a_promo_leg_can_name_its_multiplier(pick, multiplier):
    report = sleeper_alone(["--promoLeg", "NBA", "DET vs ATL", "Dee Troit", pick])
    [leg] = [l for l in entry(report, "sleeper")["legs"] if l["promo_type"]]
    assert leg["multiplier"] == multiplier


def test_a_promo_leg_on_prizepicks_has_no_multiplier():
    leg = ["NFL", "CHI vs NE", "Caleb Williams", "Over 215.5 Pass Yards @1.5"]
    with pytest.raises(cli.UserError, match="PrizePicks picks have no multiplier"):
        price({"prizepicks": boards()["prizepicks"], "sleeper": cli.Board(failed="HTTP 500")},
              promos={"prizepicks": {"promo_legs": [leg]}})


def with_free_pick():
    payload = sleeper_payload()
    [points] = [m for m in payload["lines"] if (m["subject_id"], m["wager_type"]) == ("1", "points")]
    promo = json.loads(json.dumps(points))
    for option in promo["options"]:
        option.update(line_type="line_promotion", promotion_type="line_discount", outcome_value=0.5, payout_multiplier="1.78")
    return {**payload, "promos": [promo]}


def test_a_free_pick_in_sleepers_feed_becomes_a_promo_leg_until_told_otherwise():
    found = entry(sleeper_alone([], with_free_pick()), "sleeper")
    [free] = [l for l in found["legs"] if l["promo_type"]]
    assert (free["promo_type"], free["side"], free["line"], free["multiplier"]) == ("free pick", "over", 0.5, 1.78)
    assert "no size bonus" in found["promo_note"] and found["promo"] is None
    [slip] = [s for s in found["slips"] if s["size"] == 2]
    assert [l["promo_type"] for l in slip["legs"]].count("free pick") == 1
    without = entry(sleeper_alone(["--no-promos"], with_free_pick()), "sleeper")
    assert not [l for l in without["legs"] if l["promo_type"]] and without["promo_note"] == ""


def test_a_platforms_promos_can_be_switched_off_in_platforms_json(tmp_path):
    platforms = json.loads((ROOT / "platforms.json").read_text())
    platforms["sleeper"]["promos"] = False
    root = root_with_overrides(tmp_path, platforms=platforms)
    args = cli.parse_args(["--platform", "sleeper", "--bonus"])
    with pytest.raises(cli.UserError, match="a bonus entry isn't priced on Sleeper"):
        cli.load_boards(args, root, http=None)


def only_legs(tmp_path, kinds):
    platforms = json.loads((ROOT / "platforms.json").read_text())
    platforms["sleeper"]["promos"] = {k: v for k, v in platforms["sleeper"]["promos"].items() if k in kinds}
    return root_with_overrides(tmp_path, platforms=platforms)


def test_a_kind_of_promo_a_platform_does_not_list_is_not_priced(tmp_path):
    args = cli.parse_args(["--platform", "sleeper", "--boost", "1.25"])
    with pytest.raises(cli.UserError, match="a boost isn't priced on Sleeper"):
        cli.load_boards(args, only_legs(tmp_path, ["legs"]), http=None)


def test_feed_promos_are_left_out_where_promo_legs_are_not_priced(tmp_path):
    args = cli.parse_args(["--platform", "sleeper"])
    report = cli.report_for(args, only_legs(tmp_path, ["boost"]), {"sleeper": cli.Board(with_free_pick())}, http=None,
                            now=NOW, collect=lambda *a: (sleeper_markets(), []))
    assert not [l for l in entry(report, "sleeper")["legs"] if l["promo_type"]]


def test_a_promo_on_a_whole_number_is_skipped_as_it_could_push():
    payload = with_free_pick()
    for option in payload["promos"][0]["options"]:
        option["outcome_value"] = 20
    found = entry(sleeper_alone([], payload), "sleeper")
    assert not [l for l in found["legs"] if l["promo_type"]]
    assert any("Dee Troit" in w and "whole-number line" in w for w in found["warnings"])


def test_a_capped_slip_under_a_boost_says_the_boost_comes_on_top():
    payload = sleeper_payload()
    for market in payload["lines"]:
        for option in market["options"]:
            option["payout_multiplier"] = "40"
    found = entry(sleeper_alone(["--boost", "1.25"], payload), "sleeper")
    assert "Max 2 pays at most 1000x the stake before the boost, which its EV counts" in found["warnings"]
