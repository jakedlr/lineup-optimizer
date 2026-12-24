"""getOdds: rank pick'em platforms' legs and slips by EV against devigged sportsbook odds."""

import argparse
import copy
import json
import logging
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from .matching import Config, config_file, game_id, matchup_label, parse_promo_leg
from .progress import BOOK_NAMES, raise_first_error
from .pricing import PRICING_METHODS, WORST, PromoError, price_lines, price_promo
from .slips import best_slips
from .sources import draftkings, fanduel, prizepicks, sleeper, underdog  # noqa: F401 - reached through their platforms
from .sources.http import FetchError, Http
from .sources.platforms import ADAPTERS, Platform, load_platforms

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
SPORTS = ["NFL", "NBA", "NHL", "MLB"]
BOOK_ABBR = {"draftkings": "DK", "fanduel": "FD"}
STALE_MINUTES = 30


class UserError(Exception):
    """A problem the user can fix; printed without a traceback."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --- arguments ---------------------------------------------------------------

def _boost(value: str) -> float:
    x = float(value)
    if x <= 1:
        raise argparse.ArgumentTypeError("boost must be greater than 1 (e.g. 1.4)")
    return x


def _positive(value: str) -> float:
    x = float(value)
    if x <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return x


def _ref_slip(value: str) -> tuple[str, int]:
    m = re.fullmatch(r"(power|flex)([2-8])", value.lower())
    if not m:
        raise argparse.ArgumentTypeError("use e.g. power2, flex6")
    return m[1], int(m[2])


def _board(value: str) -> tuple[str, Path]:
    platform, _, path = value.partition("=")
    if not platform or not path:
        raise argparse.ArgumentTypeError("use PLATFORM=PATH, e.g. sleeper=board.json")
    return platform.lower(), Path(path)


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="getOdds",
        description="Rank pick'em platforms' legs and slips by expected value using devigged FanDuel/DraftKings odds.",
    )
    src = p.add_argument_group("data")
    src.add_argument("--platform", dest="platforms", action="append", choices=list(ADAPTERS), metavar="PLATFORM",
                     help=f"platform to price: {', '.join(ADAPTERS)} (repeatable; default: prizepicks)")
    src.add_argument("--sports", type=lambda s: [x.strip().upper() for x in s.split(",") if x.strip()],
                     default=SPORTS, help="comma-separated leagues (default: NFL,NBA,NHL,MLB)")
    src.add_argument("--hours", type=_positive, default=24, help="only games starting within this many hours (default: 24)")
    src.add_argument("--pp-file", type=Path, help="fallback when the board fetch fails: PrizePicks projections JSON saved from a logged-in browser "
                          "(skips the fetch)")
    src.add_argument("--board", dest="boards", type=_board, action="append", default=[], metavar="PLATFORM=PATH",
                     help="read a platform's board from a saved file instead of fetching it (repeatable; "
                          "--pp-file PATH is --board prizepicks=PATH)")
    src.add_argument("--no-cache", action="store_true", help="ignore cached responses and fetch fresh odds")

    price = p.add_argument_group("pricing")
    price.add_argument("--devig", choices=PRICING_METHODS, default=WORST,
                       help="vig removal method; worst prices each leg under all four and keeps the lowest (default: worst)")
    price.add_argument("--stake", type=_positive, default=10.0, help="entry amount in dollars (default: 10)")
    price.add_argument("--payouts", type=Path, help="alternative payouts.json (PrizePicks)")

    promo = p.add_argument_group("promos (only one kind per run)")
    excl = promo.add_mutually_exclusive_group()
    excl.add_argument("--bonus", action="store_true", help="free/bonus entry: stake is not returned (Power slips only)")
    excl.add_argument("--boost", type=_boost, help="lineup payout boost, e.g. 1.4")
    excl.add_argument("--promoLeg", "--promo-leg", dest="promo_legs", nargs=4, action="append", default=[],
                      metavar=("SPORT", "GAME", "PLAYER", "PICK"),
                      help='promo leg, e.g. NFL "CHI vs NE" "Caleb Williams" "Over 215.5 Pass Yards" (repeatable). Where picks have '
                           "multipliers, end the pick with it: \"Over 0.5 Points @1.78\"; left out, a usual pick's")
    promo.add_argument("--no-promos", action="store_true", help="ignore promo lines found in the platforms' feeds")
    p.set_defaults(promos=None)  # a promo per platform, as the web app gives them

    out = p.add_argument_group("output")
    out.add_argument("--type", choices=["power", "flex"], help="only show this slip type (power is Max on Sleeper)")
    out.add_argument("--size", type=int, choices=range(2, 9), metavar="{2..8}", help="only show this slip size")
    out.add_argument("--ref-slip", type=_ref_slip, help="slip whose break-even sets each leg's edge, e.g. flex6 (default: lowest break-even)")
    out.add_argument("--top", type=int, default=25, help="number of legs to show (default: 25)")
    out.add_argument("--json", action="store_true", help="print machine-readable JSON")
    out.add_argument("-v", "--verbose", action="store_true", help="list the lines that could not be priced")
    args = p.parse_args(argv)
    args.platforms = list(dict.fromkeys(args.platforms or ["prizepicks"]))
    return args


# --- core --------------------------------------------------------------------

@dataclass
class Board:
    """What a run has of one platform: its board, or why it has none."""

    payload: dict | None = None
    info: dict | None = None  # where it came from and when it was saved, for the page
    warnings: list[str] = field(default_factory=list)
    failed: str = ""  # why there's no board


def platforms_at(root: Path) -> dict[str, Platform]:
    try:
        return load_platforms(root)
    except ValueError as e:  # a config/platforms.json that can't be used, or isn't JSON
        raise UserError(str(e)) from e


def platforms_for(args, root: Path) -> list[Platform]:
    """The platforms a run prices, in platforms.json's order."""
    known = platforms_at(root)
    if missing := [p for p in args.platforms if p not in known]:
        raise UserError(f"platforms.json has no entry for {', '.join(missing)}")
    return [p for pid, p in known.items() if pid in args.platforms]


def _args_for(args, platform: Platform):
    """The run's settings as they apply to one platform, with its own promo. `args.promos` holds one per platform
    ({id: {"bonus", "boost", "promo_legs", "no_promos"}}, each optional); without it the promo flags are the promo of
    the one platform named. Feed promos are on unless switched off."""
    own = copy.copy(args)
    if args.promos is not None:
        promo = args.promos.get(platform.id, {})
        own.bonus, own.boost = promo.get("bonus", False), promo.get("boost")
        own.promo_legs, own.no_promos = promo.get("promo_legs", []), promo.get("no_promos", False)
    if "legs" not in platform.promos:
        own.no_promos = True
    return own


def _promo_legs(own, platform: Platform, cfg: Config) -> list:
    """The promo legs entered by hand for a platform. Raises UserError for one that can't be read."""
    legs = []
    for values in own.promo_legs:
        try:
            leg = parse_promo_leg(values, cfg, platform.id)
        except ValueError as e:
            raise UserError(f"promo leg: {e}") from e
        if leg.multiplier is not None and platform.payout_model == "fixed_table":
            raise UserError(f"promo leg {leg.player}: {platform.name} picks have no multiplier")
        legs.append(leg)
    return legs


def _leg_dict(leg, cfg: Config) -> dict:
    return {
        "sport": leg.sport,
        "game": leg.game_id,
        "matchup": matchup_label(leg.game_id),
        "player": leg.player,
        "side": leg.side,
        "line": leg.line,
        "stat": leg.stat,
        "stat_label": cfg.stat_label(leg.sport, leg.stat),
        "prob": leg.prob,
        "multiplier": leg.multiplier,
        "books": dict(leg.book_probs),
        "disagreement": leg.disagreement,
        "promo_type": leg.promo_type,
        "modelled": leg.modelled,
    }


def _entry(platform: Platform, status: str, reason: str = "", **found) -> dict:
    """One platform's part of the report. `status` is "ok", "failed" or "nothing_priced", the last two with a
    `reason`; every field is there whatever the status. `estimated`: the platform guarantees no payout, so EV counts
    `payout_factor` of what it shows."""
    return {"id": platform.id, "name": platform.name, "status": status, "reason": reason, "estimated": False, "payout_factor": None,
            "board": None, "promo": None, "promo_note": "", "left_out": {}, "missing": [], "ref_slip": None, "legs": [], "slips": [], "unmatched": {},
            "unmatched_lines": [], "warnings": [], **found}


def run(args: argparse.Namespace, root: Path, payload: dict, markets: list, now: datetime, parsed=None,
        platform: Platform | None = None) -> dict:
    """Price one platform's board (PrizePicks', unless told otherwise) and build its part of the report. Raises
    UserError for fixable input problems. `parsed` is the board's (lines, feed promos) when the caller has already
    parsed it."""
    cfg = Config.load(root)
    platform = platform or platforms_at(root)["prizepicks"]
    args = _args_for(args, platform)
    model = platform.payout_model_at(root, args.payouts if platform.id == "prizepicks" else None)
    table = model.table
    warnings = []

    lines, feed_promos = parsed or platform.adapter.parse(payload, cfg, args.sports, now, args.hours)
    if feed_promos and (args.bonus or args.boost):
        warnings.append(f"ignored {len(feed_promos)} feed promo line(s): only one promo is allowed per slip")
        feed_promos = []
    elif args.no_promos:
        feed_promos = []

    manual = [replace(leg, multiplier=leg.multiplier or model.EVEN) for leg in _promo_legs(args, platform, cfg)]

    legs, unmatched = price_lines(lines, markets, cfg, args.devig)
    for promo in manual:
        try:
            legs.append(price_promo(promo, markets, cfg, args.devig))
        except PromoError as e:
            raise UserError(f"promo leg {promo.player}: {e}") from e
    for promo in feed_promos:
        try:
            legs.append(price_promo(promo, markets, cfg, args.devig))
        except PromoError as e:
            warnings.append(f"skipped {promo.promo_type} promo {promo.player}: {e}")

    # Edge reference: a cash entry (boost applied); bonus mode is Power-only.
    slip_types = ["power"] if args.bonus else list(table)
    if args.ref_slip and args.ref_slip[1] in table.get(args.ref_slip[0], {}):
        ref_type, ref_size = args.ref_slip
    else:
        ref_type, ref_size = min(
            ((t, n) for t in slip_types for n in table[t]),
            key=lambda ts: model.break_even(*ts, args.boost),
        )
    ref_be = model.break_even(ref_type, ref_size, args.boost)

    legs.sort(key=lambda l: model.leg_value(ref_type, ref_size, l.prob, l.multiplier, args.boost, l.promo), reverse=True)

    seen_games, leg_rows = set(), []
    for leg in legs:
        row = _leg_dict(leg, cfg)
        row["edge"] = leg.prob - model.leg_break_even(ref_type, ref_size, leg.multiplier, args.boost, leg.promo)
        row["same_game"] = leg.game_id in seen_games
        seen_games.add(leg.game_id)
        leg_rows.append(row)

    slips = best_slips(
        legs, model, args.stake, bonus=args.bonus, boost=args.boost,
        types=[args.type] if args.type else None, sizes=[args.size] if args.size else None,
    )

    for s in slips:
        if cap := model.cap(s.slip_type, [l.multiplier for l in s.legs], any(l.promo for l in s.legs)):
            warnings.append(f"{platform.slip_name(s.slip_type)} {s.size} pays at most {cap:g}x the stake"
                            f"{' before the boost' if args.boost else ''}, "
                            "which its EV counts")

    kind = "bonus" if args.bonus else "boost" if args.boost else "legs" if any(l.promo for l in legs) else None
    return _entry(
        platform, "ok" if legs else "nothing_priced",
        "" if legs else f"none of its {len(lines)} lines matched a sportsbook line",
        estimated=model.payout_factor is not None, payout_factor=model.payout_factor,
        promo="bonus" if args.bonus else f"boost {args.boost}x" if args.boost else "promo leg" if manual else None,
        promo_note=platform.promo_note(kind) if kind else "",
        ref_slip={"type": ref_type, "name": platform.slip_name(ref_type), "size": ref_size, "break_even": ref_be},
        legs=leg_rows,
        slips=[
            {"type": s.slip_type, "name": platform.slip_name(s.slip_type), "size": s.size, "ev": s.ev,
             "ev_pct": s.ev_pct, "legs": [_leg_dict(l, cfg) for l in s.legs]}
            for s in slips
        ],
        unmatched=dict(Counter(reason for _, reason in unmatched)),
        unmatched_lines=[
            {"sport": l.sport, "player": l.player, "stat": l.raw_stat, "line": l.line, "reason": r}
            for l, r in unmatched
        ],
        warnings=warnings,
    )


# --- I/O ---------------------------------------------------------------------

def board_needs(picks) -> dict[tuple[str, frozenset[str]], set[str]]:
    """{(sport, teams): stats} the books must price for these lines and promo legs. Unmapped stats and
    lines their platform rules out need nothing."""
    needs: dict[tuple[str, frozenset[str]], set[str]] = {}
    for pick in picks:
        if pick.stat and not getattr(pick, "unpriced", ""):
            needs.setdefault((pick.sport, pick.teams), set()).add(pick.stat)
    return needs


def collect_markets(http: Http, cfg: Config, books: dict, sports, now, hours, needs) -> tuple[list, list[str]]:
    """Fetch what the board needs from every book at once; a failing book becomes a warning, not a crash.
    Markets and warnings come back in book order, whichever book finishes first."""

    def fetch(name, collect, view) -> tuple[list, list[str]]:
        warnings = []
        try:
            with view as book_http:
                found = collect(book_http, cfg, books[name], sports, now, hours, warnings=warnings, needs=needs)
            if http.timing.get(name, {}).get("rate_limited"):
                warnings.append(f"{BOOK_NAMES.get(name, name)} rate-limited the run, so it finished one request at a "
                                "time; lower its pacing in books.json")
            return found, warnings
        except (FetchError, KeyError, ValueError) as e:
            if http.progress is not None:
                http.progress.close(name)
            return [], [*warnings, f"{name} unavailable: {e}"]
        except BaseException:
            http.stop()  # a cancelled run or a bug: the other book stops at its next request
            raise

    sources = [("draftkings", draftkings.collect), ("fanduel", fanduel.collect)]
    unusable: dict[str, tuple[list, list[str]]] = {}
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        futures = {}
        for name, collect in sources:
            try:  # views are handed out here, in book order, so timing lists the books in that order
                view = http.for_book(name, books.get(name, {}).get("pacing"))
            except ValueError as e:
                unusable[name] = ([], [f"{name} unavailable: {e}"])
                continue
            futures[name] = pool.submit(fetch, name, collect, view)
    raise_first_error([f.exception() for f in futures.values()])
    results = [unusable[name] if name in unusable else futures[name].result() for name, _ in sources]
    return [m for found, _ in results for m in found], [w for _, found in results for w in found]


def estimate_requests(progress, books: dict, sports: list[str], needs: dict):
    """Plan each book's requests from the board's needs alone; the books refine it once they've read each league.
    Set quietly: the caller's next step() announces the whole estimate at once."""
    for sport in sports:
        dk, fd = books["draftkings"]["sports"].get(sport), books["fanduel"]["sports"].get(sport)
        if dk:
            progress.planned[("draftkings", sport)] = 1 + len(draftkings.needed_subcategories(dk, sport, needs))
        if fd:
            progress.planned[("fanduel", sport)] = 1 + sum(
                len(fanduel.needed_tabs(fd, stats)) for (s, _), stats in needs.items() if s == sport
            )


def _nothing_to_price(platform: Platform, args) -> str:
    read = [s for s in args.sports if s not in platform.adapter.LEFT_OUT]
    if not read:
        return "; ".join(f"{s} is left out: {platform.adapter.LEFT_OUT[s]}" for s in args.sports)
    return (f"no {platform.name} games start in the next {args.hours:g} hours in {', '.join(read)}; "
            "try more hours or other leagues, or save a fresh board if this one is old")


def _reasons(entries) -> str:
    """Why no platform has anything: its reason, or each one's by name."""
    entries = list(entries)
    return entries[0]["reason"] if len(entries) == 1 else "; ".join(f"{e['name']}: {e['reason']}" for e in entries)


def report_for(args, root: Path, boards: dict[str, Board], http: Http, now: datetime, collect=None,
               clock=time.monotonic) -> dict:
    """Fetch the odds every board needs, once, and build the report, a part per platform. A platform that fails or has
    nothing to price doesn't stop the others; when none has anything, that's a UserError. A reference slip a
    platform doesn't offer gives way to its lowest break-even. Shared by the CLI and the web app."""
    started = clock()
    collect = collect or collect_markets
    cfg = Config.load(root)
    platforms = platforms_for(args, root)
    manual = {p.id: _promo_legs(_args_for(args, p), p, cfg) for p in platforms}

    entries: dict[str, dict] = {}  # platforms already settled: failed, or nothing to price
    parsed: dict[str, tuple] = {}
    needs: dict = {}
    for platform in platforms:
        board, own = boards[platform.id], _args_for(args, platform)
        if platform.problem and not (platform.id == "prizepicks" and args.payouts):
            entries[platform.id] = _entry(platform, "failed", platform.problem)
            continue
        if board.failed:
            entries[platform.id] = _entry(platform, "failed", board.failed)
            continue
        try:
            lines, promos = platform.adapter.parse(board.payload, cfg, args.sports, now, args.hours)
        except Exception as e:  # noqa: BLE001 - a feed that changed shape fails its own platform only
            entries[platform.id] = _entry(platform, "failed", f"its board couldn't be read ({type(e).__name__}: {e})")
            continue
        # Feed promos are dropped under these, so their games aren't worth fetching for.
        used_promos = [] if (own.no_promos or own.bonus or own.boost) else promos
        if not lines and not used_promos and not manual[platform.id]:
            entries[platform.id] = _entry(platform, "nothing_priced", _nothing_to_price(platform, args))
            continue
        parsed[platform.id] = (lines, promos)
        if lines and not any(cfg.stats.get(s, {}).get(platform.id) for s in {l.sport for l in lines}):
            board.warnings.append(f"stats.json has no {platform.name} stats for these leagues; a copy in config/ may be "
                                  "from an older version")
        for game, stats in board_needs([*lines, *used_promos, *manual[platform.id]]).items():
            needs.setdefault(game, set()).update(stats)
    if not parsed:
        raise UserError(_reasons(entries[p.id] for p in platforms))

    books = json.loads(config_file(root, "books.json").read_text())
    live_before = getattr(http, "live_requests", 0)  # the CLI may have fetched boards on this Http
    progress = getattr(http, "progress", None)
    markets, book_warnings = [], []
    if needs:  # boards of only unmapped stats have nothing to ask the books; their lines all go unpriced
        if progress:
            estimate_requests(progress, books, args.sports, needs)
            progress.step("Fetching sportsbook odds")
        markets, book_warnings = collect(http, cfg, books, args.sports, now, args.hours, needs)
    if needs and not markets:
        raise UserError("no sportsbook odds available: " + "; ".join(book_warnings or ["no markets in window"]))
    if progress:
        progress.step("Pricing lines and building slips")
    for platform in platforms:
        board = boards[platform.id]
        if platform.id in parsed:
            try:
                entries[platform.id] = run(args, root, board.payload, markets, now, parsed[platform.id], platform)
            except UserError as e:  # a promo leg no book prices
                if len(platforms) == 1:
                    raise
                entries[platform.id] = _entry(platform, "failed", str(e))
            except Exception as e:  # noqa: BLE001 - a bug met on one platform's lines fails that platform only
                if len(platforms) == 1:
                    raise
                log.exception("couldn't price %s", platform.name)
                entries[platform.id] = _entry(platform, "failed", f"it couldn't be priced ({type(e).__name__}: {e})")
        entry = entries[platform.id]
        entry["board"] = board.info
        # What its fetch had to leave out of this run: leagues, or "promos".
        missing = {what: why for what, why in ((board.payload or {}).get("missing") or {}).items()
                   if what == "promos" or what in args.sports}
        entry["missing"] = list(missing)
        entry["warnings"] = [*board.warnings,
                             *(f"{platform.name}'s {what if what == 'promos' else f'{what} lines'} couldn't be fetched ({why})"
                               for what, why in missing.items()),
                             *entry["warnings"]]
        entry["left_out"] = {s: why for s, why in platform.adapter.LEFT_OUT.items() if s in args.sports}
    if len(platforms) > 1 and all(e["status"] == "failed" for e in entries.values()):
        raise UserError(_reasons(entries[p.id] for p in platforms))
    timing = {"seconds": clock() - started, "books": dict(getattr(http, "timing", {}))}
    return {
        "settings": {"sports": args.sports, "hours": args.hours, "stake": args.stake, "devig": args.devig,
                     "platforms": [p.id for p in platforms]},
        "platforms": [entries[p.id] for p in platforms],
        "warnings": book_warnings,
        "live_requests": getattr(http, "live_requests", 0) - live_before,
        "timing": {**timing, "summary": format_timing(timing)},
    }


def _saved_board(platform: Platform, path: Path) -> Board:
    if not path.exists():
        raise UserError(f"{path} not found")
    warnings = []
    age = (time.time() - path.stat().st_mtime) / 60
    if age > STALE_MINUTES:
        warnings.append(f"{path} is {age:.0f} minutes old; {platform.name} lines may have moved")
    try:
        return Board(platform.adapter.read_feed(path.read_bytes()), warnings=warnings)
    except FetchError as e:
        raise UserError(f"{path}: {e}") from e


def load_boards(args, root: Path, http: Http) -> dict[str, Board]:
    """Each platform's board: read from its file when one was named, else fetched, all at once."""
    platforms = platforms_for(args, root)
    promo = args.bonus or args.boost is not None or args.promo_legs
    if promo and len(platforms) > 1:
        raise UserError("a promo applies to one platform: name just that one with --platform")
    if promo and (refused := platforms[0].refuses(args.bonus, args.boost, args.promo_legs)):
        raise UserError(refused)
    if args.payouts and "prizepicks" not in args.platforms:
        raise UserError("--payouts is PrizePicks' payout table, and PrizePicks isn't in the run")
    names = " or ".join(p.name for p in platforms)

    def offered(slip_type: str, size: int) -> bool:
        return any(p.offers(root, slip_type, size, args.payouts if p.id == "prizepicks" else None) for p in platforms)

    if args.ref_slip and not offered(*args.ref_slip):
        raise UserError(f"--ref-slip {args.ref_slip[0]}{args.ref_slip[1]} isn't a slip on {names}")
    if args.size and not any(offered(t, args.size) for t in ([args.type] if args.type else ["power", "flex"])):
        raise UserError(f"{names} has no {args.type or 'slip'} of {args.size} picks")
    files = dict(args.boards)
    if args.pp_file:
        files["prizepicks"] = args.pp_file
    if extra := [pid for pid in files if pid not in args.platforms]:
        raise UserError(f"a board was named for {extra[0]}, which isn't in the run: add --platform {extra[0]}")

    def load(platform: Platform) -> Board:
        if platform.id in files:
            return _saved_board(platform, files[platform.id])
        try:
            return Board(platform.adapter.read_feed(platform.adapter.fetch_raw(http)))
        except FetchError as e:
            failed = f"could not fetch the board from {platform.adapter.FEED}: {e}"
            if platform.adapter.APP_URL:
                failed += (f"\nFallback: open the app's feed in a browser logged in to {platform.name} and save the page:\n"
                           f"  {platform.adapter.APP_URL}\n"
                           "  -> Ctrl+S -> samples/projections.json, then: ./getOdds --pp-file samples/projections.json")
            return Board(failed=failed)

    with ThreadPoolExecutor(max_workers=len(platforms)) as pool:
        return dict(zip([p.id for p in platforms], pool.map(load, platforms)))


def _pct(x: float) -> str:
    return f"{x * 100:5.1f}%"


def _pick(row: dict) -> str:
    side = "Over" if row["side"] == "over" else "Under"
    return f"{side} {row['line']:g} {row['stat_label']}"


def _format_platform(entry: dict, top: int, verbose: bool) -> list[str]:
    out = ["", f"=== {entry['name'].upper()}" + (f" | {entry['promo']}" if entry["promo"] else "")
           + (" | estimated" if entry["estimated"] else "")]
    if note := entry.get("promo_note"):
        out.append(note)
    if entry["estimated"]:
        out.append(f"Estimated: {entry['name']} pays winners from a shared pool; EV counts "
                   f"{entry['payout_factor'] * 100:g}% of the payout it shows")
    out += [f"{league} left out: {why}" for league, why in entry["left_out"].items()]
    if entry["status"] != "ok":
        out.append(("nothing priced: " if entry["status"] == "nothing_priced" else "failed: ") + entry["reason"])
    pays = any(row["multiplier"] != 1 for row in entry["legs"])
    if ref := entry["ref_slip"]:
        be = _pct(ref["break_even"]).strip()
        out.append(f"Edge vs {ref['name']} {ref['size']} break-even {be} per leg" + (" that pays 1x" if pays and entry["estimated"] else ", over what it pays" if pays else ""))
    if entry["legs"]:
        out += ["", f"TOP LEGS ({min(top, len(entry['legs']))} of {len(entry['legs'])})",
                f"{'#':>3}  {'Prob':>6}  {'Edge':>6}  " + (f"{'Pays':>5}  " if pays else "") +
                f"{'Sport':<5}  {'Matchup':<10}  {'Player':<24}  {'Pick':<34}  {'Books':<18}  Notes"]
    for i, row in enumerate(entry["legs"][:top], 1):
        books = " ".join(f"{BOOK_ABBR.get(b, b)} {p * 100:.1f}" for b, p in sorted(row["books"].items()))
        notes = []
        if row["promo_type"]:
            notes.append(row["promo_type"] + (" (modelled)" if row["modelled"] else ""))
        if row["same_game"]:
            notes.append("same game")
        if row["disagreement"] >= 0.03:
            notes.append(f"books differ {row['disagreement'] * 100:.1f}pts")
        out.append(f"{i:>3}  {_pct(row['prob'])}  {row['edge'] * 100:+5.1f}%  "
                   + (f"{row['multiplier']:>4.2f}x  " if pays else "") +
                   f"{row['sport']:<5}  {matchup_label(row['game']):<10}  {row['player'][:24]:<24}  "
                   f"{_pick(row)[:34]:<34}  {books:<18}  {', '.join(notes)}")

    if entry["legs"]:
        out += ["", "BEST SLIPS (one leg per game)"]
        if not entry["slips"]:
            out.append("  none: not enough distinct games")
    for slip in entry["slips"]:
        out.append(f"  {slip['name']} {slip['size']}: EV ${slip['ev']:+.2f} ({slip['ev_pct'] * 100:+.1f}%)")
        for leg in slip["legs"]:
            tag = f"  [{leg['promo_type']}]" if leg["promo_type"] else ""
            out.append(f"      {_pct(leg['prob'])}  {leg['sport']:<4}  {matchup_label(leg['game']):<10}  "
                       f"{leg['player']} - {_pick(leg)}{tag}")

    if entry["unmatched"]:
        counts = ", ".join(f"{n} {r}" for r, n in sorted(entry["unmatched"].items(), key=lambda x: -x[1]))
        out += ["", f"Unpriced {entry['name']} lines: {counts}" + ("" if verbose else " (-v to list)")]
        if verbose:
            for u in entry["unmatched_lines"]:
                out.append(f"  {u['sport']:<4} {u['player']:<24} {u['stat']:<22} {u['line']:<7g} {u['reason']}")
    return out + [f"warning: {w}" for w in entry["warnings"]]


def format_report(report: dict, top: int, verbose: bool) -> str:
    s = report["settings"]
    out = [f"Stake ${s['stake']:g} | devig {s['devig']} | {','.join(s['sports'])} next {s['hours']:g}h"]
    for entry in report["platforms"]:
        out += _format_platform(entry, top, verbose)
    if report["warnings"] or "timing" in report:
        out.append("")
    out += [f"warning: {w}" for w in report["warnings"]]
    if "timing" in report:
        out.append(report["timing"]["summary"])
    return "\n".join(out)


def _requests(n: int) -> str:
    return f"{n} live request{'s' if n != 1 else ''}"


def format_timing(timing: dict) -> str:
    """One line: how long the run took, and how each book was reached."""
    books = []
    for book, t in timing["books"].items():
        name = BOOK_NAMES.get(book, book)
        if t["failed"]:
            books.append(f"{name} unavailable" + (f" after {_requests(t['requests'])}" if t["requests"] else ""))
        elif t["requests"]:
            books.append(f"{name} {_requests(t['requests'])} in {t['seconds']:.1f}s")
        elif t["cached"]:
            books.append(f"{name} from the odds cache")
        else:
            books.append(f"{name} made no requests")
    return f"Run took {timing['seconds']:.1f}s" + (": " + ", ".join(books) if books else "")


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    now = utcnow()
    http = Http(root / ".cache", use_cache=not args.no_cache)
    try:
        report = report_for(args, root, load_boards(args, root, http), http, now)
    except UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    print(json.dumps(report, indent=2) if args.json else format_report(report, args.top, args.verbose))
    return 0


if __name__ == "__main__":
    sys.exit(main())
