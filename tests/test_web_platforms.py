"""Several platforms behind the web app: a board store each, one run over all of them, and data from before."""

import json
import os

import pytest
from fastapi.testclient import TestClient

from ppopt.web import create_app
from tests.test_auto_runs import MARK, auto_run
from tests.test_cli import NOW, ROOT, markets, pp, pp_payload
from tests.test_config_override import root_with_overrides
from tests.test_run_platforms import entry, sleeper_markets, sleeper_payload, underdog_payload
from tests.test_web import NDJSON, feed, feed_down, saved_board, stream, upload

BOTH = {"platforms": ["prizepicks", "sleeper"]}
EVERY = {"platforms": ["prizepicks", "sleeper", "underdog"]}


def app(tmp_path, collect=None, root=ROOT, ntfy=None, **feeds):
    feeds = {"prizepicks": feed(), "sleeper": feed(sleeper_payload()), "underdog": feed(underdog_payload()), **feeds}
    collect = collect or (lambda *a: ([*markets(), *sleeper_markets()], []))
    return TestClient(create_app(static_dir=tmp_path, data_dir=tmp_path / "data", root=root, collect=collect,
                                 now=lambda: NOW, fetch_boards=feeds, clock=lambda: MARK - 100, ntfy_http=ntfy))


def test_one_run_prices_both_platforms_and_asks_for_odds_once(tmp_path):
    asked = []

    def collect(*a):
        asked.append(a)
        return [*markets(), *sleeper_markets()], []

    report = app(tmp_path, collect).post("/api/run", json=BOTH).json()
    assert [(p["id"], p["status"]) for p in report["platforms"]] == [("prizepicks", "ok"), ("sleeper", "ok")]
    assert len(asked) == 1
    assert entry(report, "sleeper")["board"]["source"] == "fetched"


LEG = {"sport": "NFL", "matchup": "CHI vs NE", "player": "Caleb Williams", "stat_label": "Pass Yards", "side": "over",
       "line": 215.5}

@pytest.mark.parametrize("down, up", [("sleeper", "prizepicks"), ("prizepicks", "sleeper")])
def test_either_platform_can_fail_alone(tmp_path, down, up):
    report = app(tmp_path, **{down: feed_down("HTTP 503")}).post("/api/run", json=BOTH).json()
    assert entry(report, up)["status"] == "ok" and entry(report, up)["legs"]
    assert entry(report, down)["status"] == "failed" and "HTTP 503" in entry(report, down)["reason"]


def test_a_failed_sleeper_fetch_falls_back_on_its_own_saved_board(tmp_path):
    app(tmp_path).post("/api/boards/sleeper/fetch")
    old = NOW.timestamp() - 45 * 60
    os.utime(tmp_path / "data" / "boards" / "sleeper.json", (old, old))
    sleeper = entry(app(tmp_path, sleeper=feed_down()).post("/api/run", json=BOTH).json(), "sleeper")
    assert sleeper["status"] == "ok"
    [warning] = sleeper["warnings"]
    assert "Sleeper's public feed" in warning and "fetched 45 min ago" in warning
    assert "Sleeper lines may have moved" in warning


def test_a_run_announces_each_platforms_board(tmp_path):
    client = app(tmp_path)
    _, events = stream(client, BOTH)
    boards = {e["platform"]: e["board"] for e in events if e["type"] == "board"}
    assert {**boards, "underdog": None} == client.get("/api/boards").json() and set(boards) == {"prizepicks", "sleeper"}
    assert events[1]["step"] == "Fetching the PrizePicks and Sleeper boards"


def test_boards_are_saved_apart(tmp_path):
    client = app(tmp_path)
    assert client.get("/api/boards").json() == {"prizepicks": None, "sleeper": None, "underdog": None}
    info = client.post("/api/boards/sleeper/fetch").json()
    assert (info["source"], info["projections"]) == ("fetched", 4)
    assert client.get("/api/boards").json() == {"prizepicks": None, "sleeper": info, "underdog": None}
    assert json.loads((tmp_path / "data" / "boards" / "sleeper.json").read_text()) == sleeper_payload()


def test_sleepers_board_cannot_be_uploaded_and_unknown_platforms_are_404(tmp_path):
    client = app(tmp_path)
    file = {"file": ("b.json", b"{}", "application/json")}
    assert client.put("/api/boards/sleeper", files=file).status_code == 409
    assert client.put("/api/boards/nosuch", files=file).status_code == 404
    assert client.post("/api/boards/nosuch/fetch").status_code == 404


def test_the_page_is_told_which_platforms_there_are(tmp_path):
    platforms = app(tmp_path).get("/api/options").json()["platforms"]
    assert [(p["id"], p["name"], p["slip_names"]["power"], p["promos"]) for p in platforms] == [
        ("prizepicks", "PrizePicks", "Power", True), ("sleeper", "Sleeper", "Max", True),
        ("underdog", "Underdog", "Standard", True)]
    notes = {p["id"]: p["promo_notes"] for p in platforms}
    assert notes["prizepicks"] == {}
    assert set(notes["sleeper"]) == set(notes["underdog"]) == {"bonus", "boost", "legs"}
    assert all("Rule not confirmed" in note for p in ("sleeper", "underdog") for note in notes[p].values())
    assert "Paid as credit" in notes["sleeper"]["boost"]
    assert [p["feed_promos"] for p in platforms] == ["tacos", "free picks", None]


@pytest.mark.parametrize("body, problem", [
    ({"platforms": ["sleeper"], "promos": {"prizepicks": {"boost": 1.5}}}, "isn't in the run"),
    ({**BOTH, "promos": {"prizepicks": {"promo_legs": [{**LEG, "multiplier": 1.5}]}}}, "PrizePicks picks have no multiplier"),
])
def test_a_promo_that_cannot_apply_is_refused(tmp_path, body, problem):
    r = app(tmp_path).post("/api/run", json=body)
    assert r.status_code == 422 and problem in r.json()["detail"]


def test_a_promo_applies_to_its_own_platform_only(tmp_path):
    client = app(tmp_path)
    plain = client.post("/api/run", json=BOTH).json()
    boosted = client.post("/api/run", json={**BOTH, "promos": {"prizepicks": {"boost": 1.5}}}).json()
    assert pp(boosted)["promo"] == "boost 1.5x" and pp(boosted)["slips"] != pp(plain)["slips"]
    assert entry(boosted, "sleeper")["slips"] == entry(plain, "sleeper")["slips"]


def test_each_platform_takes_its_own_promo_in_one_run(tmp_path):
    client = app(tmp_path)
    plain = client.post("/api/run", json=EVERY).json()
    report = client.post("/api/run", json={**EVERY, "promos": {"sleeper": {"boost": 1.25}, "underdog": {"bonus": True}}}).json()
    assert [entry(report, p)["promo"] for p in ("prizepicks", "sleeper", "underdog")] == [None, "boost 1.25x", "bonus"]
    assert (pp(report)["legs"], pp(report)["slips"]) == (pp(plain)["legs"], pp(plain)["slips"])
    [boosted], [usual] = entry(report, "sleeper")["slips"], entry(plain, "sleeper")["slips"]
    assert boosted["ev"] > usual["ev"]
    assert {s["type"] for s in entry(report, "underdog")["slips"]} == {"power"}
    assert "Rule not confirmed" in entry(report, "sleeper")["promo_note"]
    assert pp(report)["promo_note"] == ""


def test_two_promos_on_one_platform_are_refused(tmp_path):
    body = {**EVERY, "promos": {"sleeper": {"bonus": True, "boost": 1.25}, "underdog": {"bonus": True}}}
    assert app(tmp_path).post("/api/run", json=body).status_code == 422


def test_promos_are_not_saved_with_the_run_settings(tmp_path):
    client = app(tmp_path)
    client.post("/api/run", json={**EVERY, "promos": {"sleeper": {"boost": 1.25}}})
    assert "promos" not in client.get("/api/settings").json()
    saved = client.get("/api/options").json()["defaults"]
    assert client.put("/api/settings", json={**saved, "promos": {"sleeper": {"boost": 1.25}}}).status_code == 422


def test_a_promo_leg_on_sleeper_pays_its_own_multiplier(tmp_path):
    client = app(tmp_path)
    client.post("/api/boards/sleeper/fetch")
    [line] = [l for l in client.get("/api/boards/sleeper/lines").json() if l["player"] == "Dee Troit"]
    assert line.pop("multipliers") == {"over": 2.30, "under": 1.63}
    leg = {**line, "side": "over", "line": 0.5, "multiplier": 1.78}
    report = client.post("/api/run", json={"platforms": ["sleeper"], "promos": {"sleeper": {"promo_legs": [leg]}}}).json()
    [priced] = [l for l in entry(report, "sleeper")["legs"] if l["promo_type"]]
    assert (priced["player"], priced["line"], priced["multiplier"]) == ("Dee Troit", 0.5, 1.78)
    assert priced["prob"] > 0.9 and entry(report, "sleeper")["promo"] == "promo leg"
    client.post("/api/boards/prizepicks/fetch")
    assert all("multipliers" not in l for l in client.get("/api/boards/prizepicks/lines").json())


# --- auto runs ----------------------------------------------------------------------------------

def test_one_failed_platform_leaves_auto_runs_on(tmp_path):
    client = app(tmp_path, sleeper=feed_down("HTTP 503"))
    latest = auto_run(client)
    assert entry(latest["report"], "sleeper")["status"] == "failed" and pp(latest["report"])["legs"]
    assert client.get("/api/status").json()["auto"]["enabled"] is True


def test_every_platform_failing_switches_auto_runs_off_naming_each(tmp_path):
    client = app(tmp_path, sleeper=feed_down("HTTP 503"), underdog=feed_down("HTTP 502"), prizepicks=feed_down("HTTP 429"))
    auto_run(client)
    auto = client.get("/api/status").json()["auto"]
    assert auto["enabled"] is False
    assert "HTTP 503" in auto["off_reason"] and "HTTP 429" in auto["off_reason"]


class Ntfy:
    """Stands in for ntfy, keeping what it was sent."""

    def __init__(self):
        self.sent = []

    def __call__(self, method, url, headers, body, timeout):
        self.sent.append((headers["Priority"], body.decode()))
        return 200, b"{}"


def test_every_platform_failing_alerts_once_at_priority_4_naming_each(tmp_path):
    ntfy = Ntfy()
    client = app(tmp_path, ntfy=ntfy, prizepicks=feed_down("HTTP 429"), sleeper=feed_down("HTTP 503"),
                 underdog=feed_down("HTTP 502"))
    client.patch("/api/alerts", json={"topic": "pp-1"})
    auto_run(client)
    [(priority, body)] = ntfy.sent
    assert priority == "4" and all(why in body for why in ("HTTP 429", "HTTP 503", "HTTP 502"))


def test_an_alert_names_the_platform_of_each_leg(tmp_path):
    ntfy = Ntfy()
    client = app(tmp_path, ntfy=ntfy)
    client.patch("/api/alerts", json={"topic": "pp-1"})
    auto_run(client)
    [(_, body)] = ntfy.sent
    # Embiid's 35.5 is on all three boards; it's listed once, on one of them.
    assert body.count("Joel Embiid") == 1
    assert all(any(f" · {name}" in line for name in ("PrizePicks", "Sleeper", "Underdog (estimated)"))
               for line in body.splitlines())
    assert "Sleeper" in body or "Underdog" in body


# --- data from before there were platforms --------------------------------------------------------

def test_the_old_board_becomes_prizepicks_board_keeping_its_age(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "board.json").write_text(json.dumps(pp_payload()))
    (data / "board.meta.json").write_text(json.dumps({"projections": 11, "source": "fetched", "filename": None}))
    saved = NOW.timestamp() - 600
    os.utime(data / "board.json", (saved, saved))
    info = saved_board(app(tmp_path))
    assert (info["projections"], info["source"]) == (11, "fetched")
    assert info["saved_at"] == "2026-10-22T18:50:00+00:00"
    assert not (data / "board.json").exists() and not (data / "board.meta.json").exists()


def test_an_old_board_never_replaces_a_newer_one(tmp_path):
    client = app(tmp_path)
    info = upload(client).json()
    (tmp_path / "data" / "board.json").write_text("{}")
    assert saved_board(app(tmp_path)) == info


def test_an_old_latest_run_opens_as_a_prizepicks_only_report(tmp_path):
    old = json.loads((ROOT / "tests" / "fixtures" / "pp_reports.json").read_text())["boost"]
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "latest.json").write_text(json.dumps({
        "id": "abc", "started_by": "manual", "started_at": NOW.isoformat(), "finished_at": NOW.isoformat(),
        "report": {**old, "live_requests": 3}}))
    report = app(tmp_path).get("/api/report/latest").json()["report"]
    assert report["settings"]["platforms"] == ["prizepicks"] and report["live_requests"] == 3
    [only] = report["platforms"]
    assert (only["name"], only["promo"], len(only["legs"])) == ("PrizePicks", "boost 1.4x", len(old["legs"]))
    assert only["slips"][0]["name"] in ("Power", "Flex") and "legs" not in report


def test_settings_saved_before_there_were_platforms_cover_all_of_them(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "settings.json").write_text(json.dumps(
        {"sports": ["NBA"], "stake": 25.0, "hours": 12, "devig": "shin", "ref_slip": "flex6"}))
    settings = app(tmp_path).get("/api/settings").json()
    assert settings["platforms"] == ["prizepicks", "sleeper", "underdog"] and settings["stake"] == 25.0


def test_each_platform_lists_the_reference_slips_it_offers(tmp_path):
    offered = {p["id"]: p["ref_slips"] for p in app(tmp_path).get("/api/options").json()["platforms"]}
    assert "power8" in offered["sleeper"] and "power8" not in offered["prizepicks"]
    assert "flex2" in offered["prizepicks"] and "flex2" not in offered["sleeper"]


@pytest.mark.parametrize("platform, ref_slip", [("prizepicks", "power8"), ("sleeper", "flex2")])
def test_a_reference_slip_no_chosen_platform_offers_gives_the_lowest_break_even(tmp_path, platform, ref_slip):
    client = app(tmp_path)
    auto = client.post("/api/run", json={"platforms": [platform]}).json()
    got = client.post("/api/run", json={"platforms": [platform], "ref_slip": ref_slip})
    assert got.status_code == 200
    assert entry(got.json(), platform)["ref_slip"] == entry(auto, platform)["ref_slip"]


def test_a_reader_that_breaks_fails_its_own_platform_only(tmp_path):
    def broken(progress):
        raise KeyError("options")

    client = app(tmp_path, sleeper=broken)
    report = client.post("/api/run", json=BOTH).json()
    assert entry(report, "prizepicks")["status"] == "ok"
    assert entry(report, "sleeper")["status"] == "failed" and "KeyError" in entry(report, "sleeper")["reason"]


def test_a_run_over_all_three_names_them_and_marks_underdog_estimated(tmp_path):
    client = app(tmp_path)
    _, events = stream(client, {"platforms": ["prizepicks", "sleeper", "underdog"]})
    assert events[1]["step"] == "Fetching the PrizePicks, Sleeper and Underdog boards"
    report = client.get("/api/report/latest").json()["report"]
    assert [(p["id"], p["status"], p["estimated"]) for p in report["platforms"]] == [
        ("prizepicks", "ok", False), ("sleeper", "ok", False), ("underdog", "ok", True)]


ALL = ["prizepicks", "sleeper", "underdog"]


@pytest.mark.parametrize("text", [
    '{"payout_factor": "0.9"}', '{"payout_factor": 0.9}', "[]", "{oops", '{"payout_factor": 0.9, "power": {"2": 3.5}}',
    '{"payout_factor": 0.9, "power": {"2": {"2": "3.5x"}}}', '{"payout_factor": 0.9, "power": {"2": {}}}',
])
def test_a_payout_file_that_cannot_be_used_fails_its_own_platform_only(tmp_path, text):
    root = root_with_overrides(tmp_path)
    (root / "config" / "underdog_payouts.json").write_text(text)
    client = app(tmp_path, root=root)
    offered = {p["id"]: p["ref_slips"] for p in client.get("/api/options").json()["platforms"]}
    assert offered["underdog"] == [] and offered["prizepicks"]
    report = client.post("/api/run", json={"platforms": ALL}).json()
    assert [p["status"] for p in report["platforms"]] == ["ok", "ok", "failed"]
    assert "underdog_payouts.json" in entry(report, "underdog")["reason"]


def test_auto_runs_never_configured_cover_just_the_platforms_an_older_file_lists(tmp_path):
    platforms = json.loads((ROOT / "platforms.json").read_text())
    del platforms["underdog"]
    client = app(tmp_path, root=root_with_overrides(tmp_path, platforms=platforms))
    assert client.get("/api/settings").json()["platforms"] == ["prizepicks", "sleeper"]
    auto_run(client)
    latest = client.get("/api/report/latest").json()
    assert [p["id"] for p in latest["report"]["platforms"]] == ["prizepicks", "sleeper"]


def test_a_kind_of_promo_a_platform_does_not_list_is_refused_and_not_offered(tmp_path):
    platforms = json.loads((ROOT / "platforms.json").read_text())
    del platforms["sleeper"]["promos"]["boost"]
    (tmp_path / "root").mkdir()
    client = app(tmp_path, root=root_with_overrides(tmp_path / "root", platforms=platforms))
    kinds = {p["id"]: p["promo_kinds"] for p in client.get("/api/options").json()["platforms"]}
    assert kinds["sleeper"] == ["bonus", "legs"] and kinds["underdog"] == ["bonus", "boost", "legs"]
    r = client.post("/api/run", json={"platforms": ["sleeper"], "promos": {"sleeper": {"boost": 1.25}}})
    assert r.status_code == 422 and "a boost isn't priced on Sleeper" in r.json()["detail"]
