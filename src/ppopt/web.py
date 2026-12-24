"""HTTP front door to the ppopt engine. Serves the JSON API under /api and the built SPA everywhere else.

Paths come from the environment so the same code runs from a checkout and from the Docker image:
  PPOPT_ROOT      folder holding the engine's config JSON (payouts.json, books.json, ...)
  PPOPT_DATA      writable folder for the saved boards, the odds cache, the run settings, whether auto runs are on,
                  the latest run, the alert settings and what the last alert's tiers were met with
  PPOPT_WEB_DIST  built SPA
  PPOPT_ODDS_FILE optional JSON list of book markets used instead of live FanDuel/DraftKings
                  (offline runs and the e2e suite)
  PPOPT_BOARD_DIR optional folder of boards read instead of the platforms' feeds, at each fetch: one
                  <platform>.json each (the e2e suite: a missing or broken file is that platform's failed fetch)
  PPOPT_E2E       "1" enables POST /api/auto/run-now, which starts an auto run without waiting for a quarter mark,
                  and POST /api/alerts/forget, which forgets what the last alert was sent for
                  (the e2e suite)
"""

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Body, FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from . import alerts, cli
from .alerts import AlertSettings, AlertsPatch, TopicCheck
from .boards import BoardStore, move_old_board
from .matching import Config, game_id, matchup_label
from .models import BookMarket, changes_some
from .pricing import PRICING_METHODS
from .progress import Progress, raise_first_error
from .runs import Busy, Runner, Scheduler, next_mark, read_json, read_saved, write_json
from .sources.http import FetchError, Http
from .sources.platforms import ADAPTERS, PROMO_KINDS, Platform

log = logging.getLogger(__name__)
REPO = Path(__file__).resolve().parents[2]
DEFAULT_STATIC = REPO / "web" / "dist"
SETTINGS = "settings.json"
AUTO = "auto.json"
LATEST = "latest.json"
ALERTS = "alerts.json"
ALERTS_STATE = "alerts_state.json"  # each tier's qualifying legs per platform, at the last delivered alert


def ndjson(events):
    """Events as NDJSON lines. Closing the lines closes the events."""
    try:
        for event in events:
            yield json.dumps(event) + "\n"
    finally:
        events.close()


class BoardFetchFailed(Exception):
    """No platform's board could be fetched, for a run that may not fall back on saved ones (an auto run); says why."""


def board_from_folder(folder: Path, platform: str):
    """A board fetcher that reads `<platform>.json` in a folder instead of the platform's feed, fresh at each fetch."""

    def fetch(progress=None) -> bytes:
        path = Path(folder) / f"{platform}.json"
        try:
            return path.read_bytes()
        except OSError as e:
            raise FetchError(f"no board file at {path} ({e.strerror or e})") from e

    return fetch


def no_feed(progress=None) -> bytes:
    raise FetchError("no feed stands in for it")


def report_by_platform(report: dict) -> dict:
    """A report from before there were platforms, as a PrizePicks-only one; any other as it is."""
    if "platforms" in report:
        return report
    settings = dict(report["settings"])
    mode = settings.pop("mode", "cash")
    own = ("ref_slip", "legs", "slips", "unmatched", "unmatched_lines")
    legs = report["legs"]
    names = {"power": "Power", "flex": "Flex"}

    def paying(rows):
        return [{"multiplier": 1.0, **row} for row in rows]

    entry = {
        "id": "prizepicks", "name": "PrizePicks", "status": "ok" if legs else "nothing_priced",
        "reason": "" if legs else "none of its lines matched a sportsbook line", "estimated": False,
        "payout_factor": None, "board": None,
        "promo": None if mode == "cash" else mode, "left_out": {}, "missing": [],
        **{k: report[k] for k in own},
        "legs": paying(legs),
        "slips": [{**s, "name": names[s["type"]], "legs": paying(s["legs"])} for s in report["slips"]],
        "ref_slip": {**report["ref_slip"], "name": names[report["ref_slip"]["type"]]},
        "warnings": report["warnings"],
    }
    rest = {k: v for k, v in report.items() if k not in own}
    return {**rest, "settings": {**settings, "platforms": ["prizepicks"]}, "platforms": [entry], "warnings": []}


def markets_from_file(path: Path):
    """A market collector that reads canned book markets instead of fetching them."""
    rows = json.loads(Path(path).read_text())
    markets = [BookMarket(**{**r, "teams": frozenset(r["teams"])}) for r in rows]

    def collect(http, cfg, books, sports, now, hours, needs):
        if http is not None:
            http.count_live()  # canned odds stand in for the books, so a run on them is always fresh
        return [m for m in markets if m.sport in sports], []

    return collect


class PromoLegIn(BaseModel):
    """A promo pick chosen from the board, at its discounted line (the web form of --promoLeg)."""

    model_config = ConfigDict(extra="forbid")

    sport: Literal[tuple(cli.SPORTS)]
    matchup: str = Field(min_length=1)
    player: str = Field(min_length=1)
    stat_label: str = Field(min_length=1)
    side: Literal["over", "under"]
    line: float
    multiplier: float | None = Field(None, gt=0)

    def cli_values(self) -> list[str]:
        pays = f" @{self.multiplier:.4f}" if self.multiplier else ""
        return [self.sport, self.matchup, self.player, f"{self.side.title()} {self.line:g} {self.stat_label}{pays}"]


# The run settings' fields, checked alike wherever they arrive: with a run, or saved for every run.
Sports = Annotated[list[Literal[tuple(cli.SPORTS)]], Field(min_length=1)]
Stake = Annotated[float, Field(gt=0)]
Hours = Annotated[float, Field(gt=0)]
Devig = Literal[PRICING_METHODS]
RefSlip = Annotated[str, Field(pattern=r"^(power|flex)[2-8]$")]
PlatformId = Literal[tuple(ADAPTERS)]
Platforms = Annotated[list[PlatformId], Field(min_length=1)]


class SavedSettings(BaseModel):
    """The run settings every run starts from (GLOSSARY: Run settings), saved whole. Promos and fresh odds are
    per run and never part of them."""

    model_config = ConfigDict(extra="forbid")

    sports: Sports
    stake: Stake
    hours: Hours
    devig: Devig
    ref_slip: RefSlip | None = None
    platforms: Platforms | None = None  # None (saved before there were several): every platform


class SettingsPatch(BaseModel):
    """Some of the run settings, changed on top of the saved ones (or the defaults). At least one; only the
    reference slip may be null (no reference slip)."""

    model_config = ConfigDict(extra="forbid")

    sports: Sports | None = None
    stake: Stake | None = None
    hours: Hours | None = None
    devig: Devig | None = None
    ref_slip: RefSlip | None = None
    platforms: Platforms | None = None

    @model_validator(mode="after")
    def some_settings(self):
        return changes_some(self, nullable={"ref_slip"})

    def changes(self) -> dict:
        return self.model_dump(include=self.model_fields_set)


class AutoSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


class Promo(BaseModel):
    """One platform's promo for a run: at most one kind, as on the CLI."""

    model_config = ConfigDict(extra="forbid")

    bonus: bool = False
    boost: float | None = Field(None, gt=1)
    promo_legs: list[PromoLegIn] = []
    feed_promos: bool = True

    @model_validator(mode="after")
    def one_promotion(self):
        if self.kinds > 1:
            raise ValueError("use only one promo per run: bonus entry, boost or promo legs")
        return self

    @property
    def kinds(self) -> int:
        return sum([self.bonus, self.boost is not None, bool(self.promo_legs)])


class RunSettings(BaseModel):
    """What the web app may change about a run. Anything left out takes the CLI default."""

    model_config = ConfigDict(extra="forbid")

    platforms: Platforms | None = None
    sports: Sports | None = None
    stake: Stake | None = None
    hours: Hours | None = None
    devig: Devig | None = None
    ref_slip: RefSlip | None = None
    no_cache: bool = False
    promos: dict[PlatformId, Promo] = {}

    def apply(self, args):
        for name in ("platforms", "sports", "stake", "hours", "devig"):
            if (value := getattr(self, name)) is not None:
                setattr(args, name, value)
        if self.ref_slip:
            args.ref_slip = (self.ref_slip[:-1], int(self.ref_slip[-1]))
        args.no_cache = self.no_cache
        args.promos = {pid: {"bonus": promo.bonus, "boost": promo.boost, "no_promos": not promo.feed_promos,
                             "promo_legs": [leg.cli_values() for leg in promo.promo_legs]}
                       for pid, promo in self.promos.items()}
        return args


def create_app(static_dir=None, data_dir=None, root=None, collect=None, now=None, fetch_boards=None,
               clock=time.time, schedule=True, on_auto_run_end=None, e2e=None, ntfy_http=None) -> FastAPI:
    """`collect` stands in for the sportsbooks and `fetch_boards` ({platform: fetch(progress)}) for the platforms'
    feeds: each returns the board's raw bytes, unchecked, or raises FetchError; a platform left out of it can't be
    fetched. `progress` is the run's (None outside a run), there only so a run whose client has gone stops waiting;
    it is never ticked.

    Auto runs: `clock` is the schedule's wall clock (epoch seconds), whose thread runs while the app is up (its
    lifespan) unless `schedule` is False; tests drive `app.state.scheduler.tick(epoch)` instead.
    `on_auto_run_end(outcome)` hears how each auto run ended: the latest run as recorded ("report" or "error") and
    "switched_off", whether it switched auto runs off; it is heard after the run's alert has gone (or failed to),
    while the run still counts as going.
    `e2e` (default: PPOPT_E2E=1) enables `POST /api/auto/run-now` and `POST /api/alerts/forget`.

    Alerts: `ntfy_http(method, url, headers, body, timeout) -> (status, body)` stands in for HTTP to ntfy
    (`alerts.Transport`; default urllib)."""
    static_dir = Path(static_dir or os.environ.get("PPOPT_WEB_DIST") or DEFAULT_STATIC)
    data_dir = Path(data_dir or os.environ.get("PPOPT_DATA") or REPO / "data")
    root = Path(root or os.environ.get("PPOPT_ROOT") or cli.ROOT)
    if collect is None and os.environ.get("PPOPT_ODDS_FILE"):
        collect = markets_from_file(os.environ["PPOPT_ODDS_FILE"])
    move_old_board(data_dir)

    def feed_of(platform: Platform):
        if fetch_boards is not None:
            return fetch_boards.get(platform.id, no_feed)
        if os.environ.get("PPOPT_BOARD_DIR"):
            return board_from_folder(os.environ["PPOPT_BOARD_DIR"], platform.id)
        # One Http per platform for every board request the app makes, so they're paced across runs, not just within
        # one (and a push-back holds the next run's request too). No run progress: a board isn't a sportsbook request.
        # A store asks for one board at a time, so one run at a time uses it, as stops_with needs.
        board_http = Http(data_dir / "cache")

        def fetch(progress=None) -> bytes:
            with board_http.stops_with(progress):
                return platform.adapter.fetch_raw(board_http)

        return fetch

    now = now or cli.utcnow
    ntfy_http = ntfy_http or alerts.urllib_transport
    e2e = os.environ.get("PPOPT_E2E") == "1" if e2e is None else e2e

    @asynccontextmanager
    async def lifespan(app):
        if schedule:
            app.state.scheduler.start()
        try:
            yield
        finally:
            app.state.scheduler.stop()
            if (going := runner.current) is not None:
                going.cancel("the app shut down")

    app = FastAPI(title="Lineup EV Optimizer", lifespan=lifespan)
    stores: dict[str, BoardStore] = {}
    stores_lock = threading.Lock()

    def platforms() -> dict[str, Platform]:
        try:
            return cli.platforms_at(root)
        except cli.UserError as e:  # a config/platforms.json that can't be used
            raise HTTPException(500, str(e)) from e

    def store_for(platform: Platform) -> BoardStore:
        """The platform's board store, made on first use (so a bad config/platforms.json doesn't stop the app)."""
        with stores_lock:
            if platform.id not in stores:
                stores[platform.id] = BoardStore(platform, data_dir, feed_of(platform), now)
            return stores[platform.id]

    def store_named(platform: str) -> BoardStore:
        if (found := platforms().get(platform)) is None:
            raise HTTPException(404, f"no platform called {platform}")
        return store_for(found)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    def default_settings() -> dict:
        """The CLI's defaults, as run settings, but on every platform: comparing them is what the page is for."""
        d = cli.parse_args([])
        return {"sports": d.sports, "stake": d.stake, "hours": d.hours, "devig": d.devig, "ref_slip": None,
                "platforms": list(ADAPTERS)}

    @app.get("/api/options")
    def options() -> dict:
        known = platforms()
        slips = {p.id: set(p.slips(root)) for p in known.values()}

        def listed(offered) -> list[str]:
            return [f"{t}{n}" for t, n in sorted(offered, key=lambda slip: (slip[0] != "power", slip[1]))]

        return {
            "sports": cli.SPORTS,
            "devig": list(PRICING_METHODS),
            "ref_slips": listed(set().union(*slips.values())),
            "defaults": {**default_settings(), "platforms": list(known)},
            # promo_notes: what to say beside a kind of promo whose rule isn't confirmed, or that pays credit.
            # app_url: where to save a board by hand when the fetch fails, null where it can't be.
            "platforms": [{"id": p.id, "name": p.name, "slip_names": p.slip_names, "promos": bool(p.promos), "promo_kinds": [k for k in PROMO_KINDS if k in p.promos],
                           "feed_promos": p.adapter.FEED_PROMOS if "legs" in p.promos else None,
                           "promo_notes": {kind: p.promo_note(kind) for kind in p.promos if p.promo_note(kind)},
                           "ref_slips": listed(slips[p.id]), "app_url": p.adapter.APP_URL} for p in known.values()],
        }

    settings_path = data_dir / SETTINGS
    settings_lock = threading.Lock()  # held from reading the saved settings to saving them, so changes merge
    alerts_path, alerts_state_path = data_dir / ALERTS, data_dir / ALERTS_STATE
    alerts_lock = threading.Lock()  # held from reading the saved alert settings to saving them, so changes merge

    def stored_settings() -> tuple[SavedSettings | None, str | None]:
        """The saved run settings and when they were saved, or (None, None) when never saved (or unreadable)."""
        return read_saved(settings_path, SavedSettings)

    def stored_alerts() -> tuple[AlertSettings | None, str | None]:
        """The saved alert settings and when they were saved, or (None, None) when never saved (or unreadable)."""
        return read_saved(alerts_path, AlertSettings)

    # When the run and alert settings were last saved, for /api/status (polled): read from their files once, then
    # kept as each is saved, which only this app does.
    updated = {"settings": stored_settings()[1], "alerts": stored_alerts()[1]}

    def every_platform(settings: SavedSettings) -> SavedSettings:
        """These settings on platforms the app still has: all of them, when none was ever chosen or none is left."""
        try:
            known = list(cli.platforms_at(root))
        except cli.UserError:  # /api/options and the run say what's wrong with platforms.json
            known = list(ADAPTERS)
        chosen = [p for p in known if p in (settings.platforms or known)]
        return settings.model_copy(update={"platforms": chosen or known})

    def unsaved_settings() -> SavedSettings:
        return every_platform(SavedSettings(**{**default_settings(), "platforms": None}))

    def saved_settings() -> SavedSettings | None:
        saved = stored_settings()[0]
        return saved and every_platform(saved)

    def settings_view(saved: SavedSettings | None, updated_at: str | None) -> dict:
        if saved is None:
            return {**unsaved_settings().model_dump(), "saved": False, "updated_at": None}
        return {**every_platform(saved).model_dump(), "saved": True, "updated_at": updated_at}

    def save_settings(settings: SavedSettings) -> dict:
        """Save these as the run settings, stamped now. Call under settings_lock."""
        settings = every_platform(settings)
        updated_at = now().isoformat()
        write_json(settings_path, {**settings.model_dump(), "updated_at": updated_at})
        updated["settings"] = updated_at
        return settings_view(settings, updated_at)

    @app.get("/api/settings")
    def get_settings() -> dict:
        return settings_view(*stored_settings())

    @app.put("/api/settings")
    def put_settings(settings: SavedSettings) -> dict:
        with settings_lock:
            return save_settings(settings)

    @app.patch("/api/settings")
    def patch_settings(patch: SettingsPatch) -> dict:
        """Change some of the run settings, keeping the rest as saved (or the defaults, when never saved)."""
        with settings_lock:
            base = (saved_settings() or unsaved_settings()).model_dump()
            # Each field was checked as it arrived, and the base is valid, so the merge is too.
            return save_settings(SavedSettings(**{**base, **patch.changes()}))

    def alert_settings() -> AlertSettings:
        return stored_alerts()[0] or AlertSettings()

    def alerts_view(saved: AlertSettings | None, updated_at: str | None) -> dict:
        return {**(saved or AlertSettings()).view(), "saved": saved is not None,
                "updated_at": updated_at if saved else None}

    @app.get("/api/alerts")
    def get_alerts() -> dict:
        return alerts_view(*stored_alerts())

    @app.patch("/api/alerts")
    def patch_alerts(patch: AlertsPatch) -> dict:
        """Change some of the alert settings, keeping the rest as saved (or the defaults)."""
        with alerts_lock:
            changed = patch.onto(alert_settings())
            updated_at = now().isoformat()
            write_json(alerts_path, {**changed.model_dump(), "updated_at": updated_at})
            updated["alerts"] = updated_at
        return alerts_view(changed, updated_at)

    def topic_needed(settings: AlertSettings) -> None:
        if not settings.topic:
            raise HTTPException(409, "no ntfy topic set: choose one first")

    @app.post("/api/alerts/test")
    def test_alert() -> dict:
        settings = alert_settings()
        topic_needed(settings)
        test = alerts.Alert(3, alerts.TEST_ALERT_TITLE, alerts.TEST_ALERT_BODY)
        try:
            alerts.publish(test, settings.server, settings.topic, settings.token, ntfy_http)
        except alerts.SendFailed as e:
            raise HTTPException(502, str(e)) from e
        return {"sent": True}

    @app.post("/api/alerts/check")
    def check_topic(check: Annotated[TopicCheck | None, Body()] = None) -> dict:
        """Advice on whether a topic (by default the saved one) looks free to use, read with the saved server and
        token."""
        settings = alert_settings()
        topic = check.topic if check is not None and check.topic is not None else settings.topic
        if not topic:
            raise HTTPException(409, "no ntfy topic set: name one to check")
        return alerts.check(settings.server, topic, settings.token, ntfy_http)

    alert_lock = threading.Lock()  # one alert at a time: its tiers' last legs are read, it's sent, then they're saved

    def send_alert(outcome: dict) -> None:
        """Send an auto run's alert, when a topic is set, and keep how that went with the latest run, whatever
        happens: an alert the app fails to make or send is kept as not delivered, saying why (with its priority and
        title when it got that far). A tier's legs are remembered, with where the alert went, only once its alert is
        delivered: an alert the phone never got isn't a repeat."""
        settings = alert_settings()
        if not settings.topic:
            return
        alert, error = None, None
        try:
            at = datetime.fromisoformat(outcome["started_at"]).astimezone(settings.zone)
            with alert_lock:
                previous = alerts.remembered(read_json(alerts_state_path), settings.server, settings.topic)
                alert, sets = alerts.compose(outcome, settings.model_dump(), previous, at)
                try:
                    alerts.publish(alert, settings.server, settings.topic, settings.token, ntfy_http)
                except alerts.SendFailed as e:
                    error = str(e)
                    log.warning("alert not delivered: %s", error)
                if error is None:
                    try:
                        write_json(alerts_state_path, alerts.memory(sets, settings.server, settings.topic))
                    except Exception:  # noqa: BLE001 - the next alert may go at a tier again; nothing worse
                        log.exception("couldn't save what the alert's tiers were met with")
        except Exception as e:  # noqa: BLE001 - alerts never get in the way of auto runs
            log.exception("the auto run's alert failed")
            error = f"the app failed ({type(e).__name__}: {e})"
        attach_alert(outcome["id"], {"sent": error is None, "priority": alert and alert.priority,
                                     "title": alert and alert.title, "error": error})

    @app.post("/api/alerts/forget")
    def forget_alerted() -> dict:
        """Forget each tier's last qualifying legs, so the next alert isn't taken for a repeat (the e2e suite's
        specs each start from none)."""
        if not e2e:
            raise HTTPException(404, "not found")
        with alert_lock:
            alerts_state_path.unlink(missing_ok=True)
        return {"forgotten": True}

    # Auto runs on or off, and why they were switched off when a run did it. Saved on every change.
    stored = read_json(data_dir / AUTO)
    stored = stored if isinstance(stored, dict) else {}
    auto = {"enabled": stored.get("enabled") is True, "off_reason": stored.get("off_reason")}
    auto_lock = threading.Lock()

    def set_auto(enabled: bool, off_reason: str | None = None) -> None:
        with auto_lock:
            auto.update(enabled=enabled, off_reason=off_reason)
            write_json(data_dir / AUTO, {"enabled": enabled, "off_reason": off_reason})

    def auto_on() -> bool:
        with auto_lock:
            return auto["enabled"]

    def auto_status() -> dict:
        with auto_lock:
            enabled, off_reason = auto["enabled"], auto["off_reason"]
        at = datetime.fromtimestamp(next_mark(clock()), timezone.utc).isoformat() if enabled else None
        return {"enabled": enabled, "next_run_at": at, "off_reason": off_reason}

    @app.put("/api/auto")
    def put_auto(switch: AutoSwitch) -> dict:
        set_auto(switch.enabled)  # switching on clears why they were last switched off
        return auto_status()

    # The latest finished run, as recorded (kept in memory too: a report runs to hundreds of KB). A run recorded
    # before runs had ids has none, and one recorded before there were platforms opens as a PrizePicks-only report.
    stored = read_json(data_dir / LATEST)
    if not (isinstance(stored, dict) and {"started_by", "started_at", "finished_at"} <= set(stored)):
        stored = None
    elif "report" in stored:
        try:
            stored["report"] = report_by_platform(stored["report"])
        except (KeyError, TypeError):  # not a report this app wrote
            stored = None
    latest = {"entry": stored and {"id": None, **stored}}
    latest_lock = threading.Lock()  # held from keeping a latest run to saving it, so saves land in the same order

    def keep(entry: dict) -> None:
        """Keep this run as the latest, then save it. Call under latest_lock. A failed save is logged: the page still
        sees the run until the app restarts."""
        latest["entry"] = entry
        try:
            write_json(data_dir / LATEST, entry)
        except Exception:  # noqa: BLE001 - the run already ended; only its keeping across a restart is lost
            log.exception("couldn't save the latest run")

    def record(entry: dict) -> None:
        with latest_lock:
            keep(entry)

    def attach_alert(run_id: str, alert: dict) -> None:
        """Add how its alert went to the latest run. The alert is sent while its run still counts as going, so no
        later run can have taken its place; checked all the same."""
        with latest_lock:
            entry = latest["entry"]
            if entry is not None and entry["id"] == run_id:
                keep({**entry, "alert": alert})

    runner = app.state.runner = Runner(now, record)

    @app.get("/api/status")
    def status() -> dict:
        going, entry = runner.current, latest["entry"]
        return {
            "auto": auto_status(),
            "running": going and {"id": going.id, "started_by": going.started_by,
                                  "started_at": going.started_at.isoformat()},
            "latest": entry and {"id": entry["id"], "started_by": entry["started_by"],
                                 "started_at": entry["started_at"], "finished_at": entry["finished_at"],
                                 "ok": "report" in entry, "error": entry.get("error"), "alert": entry.get("alert")},
            "settings_updated_at": updated["settings"],
            "alerts_updated_at": updated["alerts"],
        }

    @app.get("/api/boards")
    def get_boards() -> dict:
        """{platform: its saved board's info, or null}."""
        return {p.id: store_for(p).info() for p in platforms().values()}

    @app.post("/api/boards/{platform}/fetch")
    def fetch_board_now(platform: str) -> dict:
        """Fetch a platform's board and save it (the page does on opening, when it has none or it's stale). A board
        fetched under a minute ago is returned as it is."""
        store = store_named(platform)
        try:
            return store.refresh()
        except FetchError as e:
            raise HTTPException(502, f"couldn't fetch the board from {store.platform.adapter.FEED}: {e}") from e

    @app.get("/api/boards/{platform}/lines")
    def board_lines(platform: str, sports: Annotated[str | None, Query()] = None,
                    hours: Annotated[float | None, Query(gt=0)] = None) -> list[dict]:
        """Priceable standard lines on the board, for building promo legs."""
        store = store_named(platform)
        if (payload := store.payload()) is None:
            raise HTTPException(409, "no board yet: fetch or upload one")
        defaults = cli.parse_args([])
        wanted = [x.strip().upper() for x in sports.split(",")] if sports else defaults.sports
        cfg = Config.load(root)
        lines, _ = store.platform.adapter.parse(payload, cfg, wanted, now(), hours or defaults.hours)
        rows = {
            (l.player, cfg.stat_label(l.sport, l.stat), l.line, l.sport, matchup_label(game_id(l.sport, l.teams)),
             tuple(sorted(l.multipliers.items())))
            for l in lines if l.stat and not l.unpriced
        }
        return [
            {"sport": sport, "matchup": matchup, "player": player, "stat_label": label, "line": line,
             **({"multipliers": dict(multipliers)} if multipliers else {})}
            for player, label, line, sport, matchup, multipliers in sorted(rows)
        ]

    @app.put("/api/boards/{platform}")
    def put_board(platform: str, file: UploadFile) -> dict:
        # A plain def: FastAPI runs it on a worker thread, so parsing a big board doesn't stall the server.
        store = store_named(platform)
        if store.platform.adapter.APP_URL is None:
            raise HTTPException(409, f"{store.platform.name}'s board can only be fetched, not uploaded")
        try:
            return store.upload(file.file.read(), file.filename)
        except FetchError as e:
            raise HTTPException(422, f"that file isn't a {store.platform.name} projections feed (expected a JSON "
                                     "object with a \"data\" list)") from e

    def run_work(args, fallback: bool = True):
        """What a run does, given its settings: fetch every platform's board at once (or reuse it, or with `fallback`
        take the saved one when the fetch fails) and price them against the sportsbooks. Without `fallback`, raises
        BoardFetchFailed when no board could be fetched."""

        def report(progress: Progress, announce) -> dict:
            chosen = cli.platforms_for(args, root)
            names = [p.name for p in chosen]
            listed = " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))
            progress.step(f"Fetching the {listed} board{'s' if len(names) > 1 else ''}")

            def board(platform: Platform) -> cli.Board:
                # The run keeps the board it fetched (or fell back to): a later save can't change what it reports on.
                found = store_for(platform).for_run(progress, fresh=args.no_cache,  # "Fresh odds": fresh boards too
                                                    fallback=fallback)
                if not found.failed and not found.warnings:  # the page shows it now, not when the report lands
                    announce({"type": "board", "platform": platform.id, "board": found.info})
                return found

            with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
                futures = {p.id: pool.submit(board, p) for p in chosen}
            raise_first_error([f.exception() for f in futures.values()])
            boards = {pid: f.result() for pid, f in futures.items()}
            if not fallback and all(b.failed for b in boards.values()):
                raise BoardFetchFailed("; ".join(b.failed for b in boards.values()))
            http = Http(data_dir / "cache", use_cache=not args.no_cache, progress=progress)
            return cli.report_for(args, root, boards, http, now(), collect=collect)

        return report

    def start(work, started_by: str, **kw):
        try:
            return runner.start(work, started_by, **kw)
        except Busy as e:
            going = e.run
            by = "auto run" if going.started_by == "auto" else "manual run"
            # No clock time: the server's zone isn't the viewer's; the page shows started_at from /api/status.
            raise HTTPException(409, f"a run is already going ({by})") from e

    @app.post("/api/run", response_model=None)
    def run(request: Request, settings: Annotated[RunSettings | None, Body()] = None):
        settings = settings or RunSettings()
        args = settings.apply(cli.parse_args([]))
        known = platforms()
        for pid in (pid for pid, promo in settings.promos.items() if promo.kinds):
            if pid not in args.platforms:
                raise HTTPException(422, f"a promo was given for {pid}, which isn't in the run")
            promo = settings.promos[pid]
            if refused := known[pid].refuses(promo.bonus, promo.boost, promo.promo_legs):
                raise HTTPException(422, refused)
        events = start(run_work(args), "manual", watch=True)
        if "application/x-ndjson" not in request.headers.get("accept", ""):
            *_, end = events
            if end["type"] == "error":
                raise HTTPException(422, end["detail"])
            return end["report"]
        # Closing this stream (Starlette does when the client goes away) cancels the run.
        return StreamingResponse(ndjson(events), media_type="application/x-ndjson")

    def start_auto() -> bool:
        """Start an auto run, as a quarter mark does: while auto runs are on and no run is going. It prices the
        saved run settings with feed promos and cached odds. A platform whose board can't be fetched is reported as
        failed; when none can, auto runs switch off."""
        if not auto_on():
            return False
        saved = saved_settings() or unsaved_settings()
        priced = run_work(RunSettings(**saved.model_dump()).apply(cli.parse_args([])), fallback=False)
        switched_off = False

        def work(progress, announce):
            nonlocal switched_off
            try:
                return priced(progress, announce)
            except BoardFetchFailed as e:
                reason = f"{e}, so auto runs were switched off"
                set_auto(False, reason)
                switched_off = True
                raise cli.UserError(reason) from e

        def ended(entry: dict) -> None:
            """Heard while the run still counts as going (Runner.start's `on_end`), so its alert is part of it."""
            outcome = {**entry, "switched_off": switched_off}
            try:
                send_alert(outcome)
            finally:
                if on_auto_run_end is not None:
                    on_auto_run_end(outcome)

        try:
            runner.start(work, "auto", on_end=ended)
        except Busy:
            return False  # this mark is skipped
        return True

    app.state.scheduler = Scheduler(start_auto, clock)

    @app.post("/api/auto/run-now")
    def run_auto_now() -> dict:
        """Start an auto run now, as the next quarter mark would (the e2e suite can't wait for one)."""
        if not e2e:
            raise HTTPException(404, "not found")
        return {"started": start_auto()}

    @app.get("/api/run/live", response_model=None)
    def run_live():
        """The run in progress, whoever started it: where it is now, then its events as they happen. Leaving
        doesn't stop it."""
        going = runner.current
        if going is None:
            return Response(status_code=204)
        return StreamingResponse(ndjson(going.watch()), media_type="application/x-ndjson")

    @app.get("/api/report/latest")
    def latest_report() -> dict:
        entry = latest.get("entry")
        if entry is None:
            raise HTTPException(404, "no run has finished yet")
        # The alert is null for a manual run, an auto run with no topic set, and an auto run whose alert is going.
        return {**entry, "alert": entry.get("alert")}

    @app.get("/api/{rest:path}", include_in_schema=False)
    def api_not_found(rest: str):
        raise HTTPException(404, "not found")

    @app.get("/{rest:path}", include_in_schema=False)
    def spa(rest: str):
        root_dir = static_dir.resolve()
        candidate = (root_dir / rest).resolve()
        if rest and candidate.is_file() and root_dir in candidate.parents:
            return FileResponse(candidate)
        index = root_dir / "index.html"
        if not index.is_file():
            raise HTTPException(404, "UI not built: run `npm run build` in web/")
        return FileResponse(index)

    return app


app = create_app()
