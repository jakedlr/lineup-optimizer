import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ppopt import cli
from ppopt.sources.platforms import load_platforms
from ppopt.web import create_app, report_by_platform
from tests.test_cli import FIX, NOW, markets, pp_payload, run
from tests.test_config_override import root_with_overrides

ROOT = Path(__file__).resolve().parents[1]
PRIZEPICKS = json.loads((ROOT / "platforms.json").read_text())["prizepicks"]


@pytest.mark.parametrize("mode, argv", [("cash", []), ("boost", ["--boost", "1.4"]), ("bonus", ["--bonus"])])
def test_prizepicks_report_is_what_it_was_before_there_were_platforms(mode, argv):
    recorded = json.loads((FIX / "pp_reports.json").read_text())  # by commit b6e395b, on the same board and odds
    report = json.loads(json.dumps(run(argv)))
    assert report.pop("promo_note") == ""  # new since; PrizePicks' promo rules need no note
    report["warnings"] = [w.replace("one promo is allowed per slip", "one promotion is allowed per lineup")
                          for w in report["warnings"]]  # reworded since
    assert report == report_by_platform(recorded[mode])["platforms"][0]


def test_an_unknown_payout_model_is_refused_by_name(tmp_path):
    root = root_with_overrides(tmp_path, platforms={"prizepicks": {**PRIZEPICKS, "payout_model": "raffle"}})
    with pytest.raises(ValueError, match=r"platforms\.json: prizepicks has an unknown payout model 'raffle'"):
        load_platforms(root)


def test_a_run_reports_a_bad_platforms_file_as_a_problem_the_user_can_fix(tmp_path):
    root = root_with_overrides(tmp_path, platforms={"prizepicks": {**PRIZEPICKS, "payout_model": "raffle"}})
    with pytest.raises(cli.UserError, match="raffle"):
        cli.run(cli.parse_args([]), root, pp_payload(), markets(), NOW)


@pytest.mark.parametrize("promos, kinds", [(True, {"bonus", "boost", "legs"}), (False, set()),
                                           ({"boost": {"confirmed": True}}, {"boost"})])
def test_the_kinds_of_promo_a_platform_prices(tmp_path, promos, kinds):  # true or false in a file from before the kinds
    root = root_with_overrides(tmp_path, platforms={"prizepicks": {**PRIZEPICKS, "promos": promos}})
    assert set(load_platforms(root)["prizepicks"].promos) == kinds


@pytest.mark.parametrize("promos", [{"raffle": {}}, ["boost"], {"boost": True}])
def test_unreadable_promo_rules_are_refused(tmp_path, promos):
    root = root_with_overrides(tmp_path, platforms={"prizepicks": {**PRIZEPICKS, "promos": promos}})
    with pytest.raises(ValueError, match="platforms.json: prizepicks"):
        load_platforms(root)


def test_a_platforms_override_is_used(tmp_path):
    root = root_with_overrides(tmp_path, platforms={"prizepicks": {**PRIZEPICKS, "payouts": "mine.json"}})
    (root / "config" / "mine.json").write_text(json.dumps({"power": {"2": {"2": 3.0}}}))
    report = cli.run(cli.parse_args([]), root, pp_payload(), markets(), NOW)
    assert [(s["type"], s["size"]) for s in report["slips"]] == [("power", 2)]


@pytest.mark.parametrize("platforms, problem", [
    ({}, "no entry for prizepicks"),
    ({"prizepicks": {"name": "PrizePicks"}}, "prizepicks is missing payout_model"),
    ({"prizepicks": PRIZEPICKS, "nosuch": PRIZEPICKS}, "nosuch has no board reader"),
    ([], "platforms.json: needs an object"),
    ({"prizepicks": None}, "prizepicks needs an object"),
    ({"prizepicks": {**PRIZEPICKS, "payouts": None}}, "prizepicks's payouts must name a file"),
    ({"prizepicks": {**PRIZEPICKS, "payouts": "nope.json"}}, "prizepicks's payouts file nope.json doesn't exist"),
])
def test_an_unusable_platforms_file_says_what_is_wrong(tmp_path, platforms, problem):
    with pytest.raises(ValueError, match=problem):
        load_platforms(root_with_overrides(tmp_path, platforms=platforms))


def test_the_page_s_options_come_from_the_overridden_payout_table(tmp_path):
    root = root_with_overrides(tmp_path, platforms={"prizepicks": {**PRIZEPICKS, "payouts": "mine.json"}})
    (root / "config" / "mine.json").write_text(json.dumps({"power": {"2": {"2": 3.0}}}))
    app = TestClient(create_app(static_dir=tmp_path, data_dir=tmp_path / "data", root=root))
    assert app.get("/api/options").json()["ref_slips"] == ["power2"]


def test_a_platforms_file_that_is_not_json_is_named(tmp_path):
    root = root_with_overrides(tmp_path)
    (root / "config" / "platforms.json").write_text("{oops")
    with pytest.raises(ValueError, match=r"^platforms\.json: not valid JSON"):
        load_platforms(root)


def test_the_page_is_told_what_is_wrong_with_the_platforms_file(tmp_path):
    root = root_with_overrides(tmp_path, platforms={"prizepicks": {**PRIZEPICKS, "payout_model": "raffle"}})
    answer = TestClient(create_app(static_dir=tmp_path, data_dir=tmp_path / "data", root=root)).get("/api/options")
    assert answer.status_code == 500 and "unknown payout model 'raffle'" in answer.json()["detail"]


def test_an_override_from_before_promos_were_recorded_still_prices_prizepicks_promos(tmp_path):
    old = {k: v for k, v in PRIZEPICKS.items() if k != "promos"}
    assert load_platforms(root_with_overrides(tmp_path, platforms={"prizepicks": old}))["prizepicks"].promos
