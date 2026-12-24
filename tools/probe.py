"""Look at the platforms' live feeds: a few polite, unauthenticated GETs each. Never part of a run.

    .venv/bin/python tools/probe.py                 # the platforms being built
    .venv/bin/python tools/probe.py parlayplay      # any it knows

Raw responses go to samples/probe/<platform>/ (ignored by git); what they hold is summarised on screen. Platforms are
probed side by side, but each host gets one request at a time with a pause between. Any refusal (403, 429, a challenge
page) ends that platform's probe: nothing is retried and nothing works around a block (ADR 0005).
"""

import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "samples" / "probe"
PAUSE = 2.0  # seconds between requests to one platform

SLEEPER = "https://api.sleeper.app"
DABBLE = "https://api.dabble.com"
UNDERDOG = "https://api.underdogfantasy.com"
PARLAYPLAY = "https://parlayplay.io/api/v1"
PARLAYPLAY_HEADERS = {"Referer": "https://parlayplay.io/", "X-Requested-With": "XMLHttpRequest",
                      "X-Parlay-Request": "1"}


class Refused(Exception):
    """The platform said no, or answered with something that isn't JSON."""


class Probe:
    """One platform's probe: fetches, saves what came back and gathers lines to print."""

    def __init__(self, platform: str, headers: dict | None = None):
        self.platform, self.headers, self.report, self._last = platform, headers or {}, [f"=== {platform}"], None
        (OUT / platform).mkdir(parents=True, exist_ok=True)

    def say(self, text: str):
        self.report.append(f"  {text}")

    def counts(self, label: str, values, top: int = 60):
        found = Counter(str(v) for v in values)
        self.say(f"{label} ({len(found)}): " + ", ".join(f"{v} {n}" for v, n in found.most_common(top)))

    def get(self, name: str, url: str):
        from scrapling.fetchers import Fetcher

        if self._last is not None:
            time.sleep(max(0.0, self._last + PAUSE - time.monotonic()))
        started = time.monotonic()
        page = Fetcher.get(url, impersonate="chrome", headers={"Accept": "application/json", **self.headers},
                           timeout=30, retries=1)
        self._last = time.monotonic()
        body = page.body if isinstance(page.body, bytes) else page.body.encode()
        self.say(f"GET {url} -> {page.status}, {len(body) / 1e6:.2f} MB, {self._last - started:.1f}s")
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        (OUT / self.platform / f"{name}{'.json' if data is not None else '.txt'}").write_bytes(body)
        if page.status != 200 or data is None:
            raise Refused(f"HTTP {page.status}: {body[:200]!r}")
        return data


def sleeper(p: Probe):
    lines = p.get("lines", f"{SLEEPER}/lines/available?dynamic=true&include_preseason=true&enable_one_sided_lines=true")
    p.say(f"{len(lines)} markets; market keys {sorted(lines[0])}; option keys {sorted(lines[0]['options'][0])}")
    p.counts("sports", (m.get("sport") for m in lines))
    p.counts("line types", (m.get("line_type") for m in lines))
    p.counts("game status", (m.get("game_status") for m in lines))
    for sport in sorted({m.get("sport") for m in lines} & {"nfl", "nba", "nhl", "mlb"}):
        p.counts(f"{sport} stats", (m.get("wager_type") for m in lines if m.get("sport") == sport))
    p.say("e.g. " + json.dumps(lines[0])[:1500])
    promos = p.get("promos", f"{SLEEPER}/lines/promos?enable_one_sided_lines=true")
    p.say(f"{len(promos)} promos " + json.dumps(promos)[:600])
    games = p.get("games", f"{SLEEPER}/scores/lines_game_picker")
    p.say("games: " + json.dumps(games)[:900])
    for sport in ("nba", "nfl"):
        players = p.get(f"players_{sport}", f"{SLEEPER}/v1/players/{sport}")
        p.say(f"{len(players)} {sport} players; e.g. " + json.dumps(next(iter(players.values())))[:300])


def dabble(p: Probe):
    active = p.get("competitions", f"{DABBLE}/competitions/active/")["data"]["activeCompetitions"]
    p.counts("competitions", (c.get("name") for c in active))
    for name in ("NFL", "NBA", "US NHL", "US Major League Baseball"):
        for comp in [c for c in active if c.get("name") == name][:1]:
            fixtures = p.get(f"fixtures_{comp['id']}", f"{DABBLE}/competitions/{comp['id']}/sport-fixtures"
                             "?exclude[]=markets&exclude[]=selections&exclude[]=prices")["data"]
            p.say(f"{name}: {len(fixtures)} fixtures; e.g. " + json.dumps(fixtures[:1])[:700])
            for fixture in fixtures[:1]:
                data = p.get(f"details_{fixture['id']}",
                             f"{DABBLE}/sportfixtures/details/{fixture['id']}?filter=dfs-enabled")["data"]
                props, prices = data.get("playerProps") or [], data.get("prices") or []
                p.say(f"{name}: {len(props)} prop sides, {len(prices)} prices; detail keys {sorted(data)}")
                p.counts(f"{name} stats", ("+".join(sorted(x.get("stats") or [])) for x in props))
                p.counts(f"{name} line types", (x.get("lineType") for x in props))
                p.say("e.g. " + json.dumps(props[:2])[:900] + " " + json.dumps(prices[:2])[:500])


def underdog(p: Probe):
    for sport in ("NFL", "NBA", "NHL"):
        data = p.get(f"lines_{sport}", f"{UNDERDOG}/v1/over_under_lines?sport_id={sport}")
        lines = data["over_under_lines"]
        p.say(f"{sport}: {len(lines)} lines; keys {sorted(data)}")
        if not lines:
            continue
        p.counts(f"{sport} prediction market", (x["over_under"].get("prediction_market") for x in lines))
        p.counts(f"{sport} stats", (x["over_under"]["appearance_stat"]["stat"] for x in lines))
        p.counts(f"{sport} line types", (x.get("line_type") for x in lines))
        p.counts(f"{sport} multipliers", (o.get("payout_multiplier") for x in lines for o in x["options"]), 25)
        p.say("e.g. " + json.dumps(lines[0])[:1500])


def parlayplay(p: Probe):
    data = p.get("offering", f"{PARLAYPLAY}/crossgame/offering/")
    players = data.get("players") or data.get("offerings") or []
    p.say(f"{len(players)} players; keys {sorted(data)}")
    p.counts("leagues", (x["match"]["league"].get("leagueNameShort") for x in players))
    p.counts("stats", (f"{x['match']['league'].get('leagueNameShort')}:{s.get('challengeName')}"
                       for x in players for s in x["stats"]), 100)
    p.say("e.g. " + json.dumps(players[:1])[:2500])


PROBES = {"sleeper": sleeper, "dabble": dabble, "underdog": underdog, "parlayplay": parlayplay}
CURRENT = ("sleeper", "underdog")  # the rest wait (docs/EXPANSION.md §12): asked only when named


def probe(platform: str) -> str:
    p = Probe(platform, PARLAYPLAY_HEADERS if platform == "parlayplay" else None)
    try:
        PROBES[platform](p)
    except Refused as e:
        p.say(f"STOPPED: {e}")
    except Exception as e:  # noqa: BLE001 - a changed shape is a finding; the raw response is saved
        p.say(f"UNEXPECTED: {type(e).__name__}: {e}")
    return "\n".join(p.report)


def main(names: list[str]) -> int:
    if unknown := set(names) - set(PROBES):
        print(f"unknown platform {', '.join(sorted(unknown))}; choose from {', '.join(PROBES)}", file=sys.stderr)
        return 2
    names = names or list(CURRENT)
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        for report in pool.map(probe, names):
            print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
