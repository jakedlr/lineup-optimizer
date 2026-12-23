# PrizePicks EV Optimizer

Finds the PrizePicks picks with the best expected value (EV) by comparing them against what the
big sportsbooks think will happen, then builds the best lineups from them. Press **Run** and read
the best slips: it fetches the PrizePicks board and the odds itself. A command-line version does the same.

> **Disclaimer.** This project is for educational and informational purposes only. Nothing it
> outputs is financial, betting or any other kind of advice, and its probabilities are estimates
> that can be wrong. I do not condone or encourage gambling. If you choose to play, follow the laws
> where you live, only risk money you can afford to lose, and if gambling stops being fun, help is
> available at 1-800-GAMBLER (US).

---

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) and a US network location where FanDuel and
DraftKings load normally (no VPN).

```bash
git clone https://github.com/jakedlr/lineup-optimizer.git
cd lineup-optimizer
docker compose up -d --build
```

Open <http://localhost:8000>. Stop it with `docker compose down`. Your saved board survives restarts;
it lives in a Docker volume. To use another port: `PPOPT_PORT=8080 docker compose up -d`.

The app runs on your own machine on purpose: the sportsbooks only answer requests from a US
connection, so it can't be hosted for you.

## Using the app

The page reads top to bottom: the board, the setup (**Run settings**, **Promos**, **Phone alerts**), then Run, then
the report. On a phone, Run and the *Auto runs* switch also stay in a bar at the foot of the screen.

1. **The board fetches itself.** Opening the page fetches the PrizePicks board if there's none yet or
   it's over 30 minutes old, and every run fetches a fresh one first (or reuses one fetched in the last minute). The page shows where the board
   came from and when. If the fetch fails, the run uses the last saved board and says so, and
   *Board fetch failing? Upload one instead* lets you drop in one saved from your browser (below).
2. **Pick your settings** in **Run settings**: leagues and stake, and under *Advanced* hours ahead, the devig
   method (worst case of the four by default), which slip the edge is measured against, and how many legs to
   list. *Fresh odds*, beside Run, skips the 1-minute odds cache for one run.
3. **Choose a promo** in **Promos**, if you have one: a bonus (free) entry, a payout boost, or promo legs picked
   from the board (search a player, choose the stat, set Over/Under and the discounted line). Promo
   lines already in the feed, such as tacos, are included unless you untick them.
4. **Run.** A progress bar under Run shows the board fetch and the requests to the sportsbooks as they go (usually under a minute,
   instant when the odds are cached). Then the report: **Best Slips**, **Top Legs** and anything
   **Unpriced**, with any warnings above them.

The slip type and size filters and the number of legs change the view without running again.
*Download JSON* saves the whole report. Run settings (leagues, stake, hours, devig, reference slip) are
saved in the app, so every browser and every auto run uses the same ones; the number of legs, the slip
filters, notifications and the theme are remembered per browser. Promos and *Fresh odds* are never
saved, since they apply to one entry. The theme follows your system, or pick Light or Dark at the foot of the page.

**Auto runs.** Switch on *Auto runs* next to Run and the app runs by itself at :00, :15, :30 and :45,
with or without the page open, using the saved run settings (feed promos included, no other
promos). It stays on across restarts while the container is up. A quarter hour that finds a run
already going is skipped. If the board can't be fetched, auto runs switch themselves off and the page
says why. The page always opens on the latest run's report, labelled *Auto run · 14:15* or
*Run · 14:08*, and an open page follows an auto run as it happens.

**Phone alerts.** Install the [ntfy](https://ntfy.sh) app, open **Phone alerts**, press *Random* for a
hard-to-guess topic (anyone who knows a public topic's name can read and post to it), and subscribe to
it in the app (*Send test* checks it arrives). Every auto run then pushes its six best legs (one per
game) to your phone. It's loud only when it matters: **High** (priority 4, default 3+ games with a leg at
+1.0% edge or better) or **Medium** (priority 3, +0.5%), each adjustable and switchable; otherwise,
or when a tier has no new leg since its last alert, it arrives silently at priority 1. A board
fetch that fails, switching auto runs off, alerts at priority 4. *Check* says whether a topic looks
unused, has recent messages, or is reserved; *Server and token* points at a self-hosted or protected
topic and sets the time zone of alert titles (the browser's, at first).

## How it works

PrizePicks doesn't show odds. It just offers lines, like *Caleb Williams over/under 246.5 pass
yards*. Sportsbooks such as FanDuel and DraftKings price those same lines (e.g. Over −111 /
Under −113), and those prices reveal how likely each outcome is. This tool uses that:

1. **Get the PrizePicks board.** It reads every upcoming standard line in the leagues you choose.
2. **Get the sportsbook prices.** It fetches matching player props from FanDuel and DraftKings.
3. **Remove the bookmaker's cut ("vig").** Sportsbook prices on both sides always add up to more
   than 100%. That extra is their margin. Removing it leaves a fair probability for each side.
   Only lines priced on **both** sides are used, because a one-sided price hides how much margin
   is baked in.
4. **Score each pick.** Every PrizePicks line gets a win probability (averaged across books) and
   an *edge*: how far that probability is above what you need to break even.
5. **Build lineups.** Using PrizePicks' payout table, it finds the highest-EV Power and Flex
   lineup for every size, using **at most one pick per game** so that picks don't influence
   each other.

Promos are supported too: free/bonus entries, payout boosts, and discounted "promo" lines
such as tacos.

## Getting the PrizePicks board

The app and the CLI fetch the board themselves from PrizePicks' partner feed
(`partner-api.prizepicks.com`), which serves the same lines as the website without its anti-bot
protection ([ADR 0002](docs/adr/0002-board-from-partner-feed.md)). That endpoint is undocumented and
could close, so saving the board from your own browser stays as the fallback:

1. Log in at <https://app.prizepicks.com>.
2. In the same browser, open
   `https://api.prizepicks.com/projections?per_page=1000&single_stat=true&game_mode=pickem`
   and complete the "verify you're human" check if one appears.
3. Press **Ctrl+S** to save it as a `.json` file, then drop it on the app. For the command line,
   save it as `samples/projections.json` in this folder. On WSL the path is
   `\\wsl.localhost\Ubuntu\home\<you>\lineup-optimizer\samples\projections.json`
   (adjust for your distro and clone location).

   If that page won't load: open DevTools (**F12**) on app.prizepicks.com, go to **Network**,
   filter for `projections`, refresh, then right-click the request → **Copy → Copy response**
   and paste it into that file.

Lines move during the day, so a saved board goes stale: both the app and the CLI warn when the
board is more than 30 minutes old.

## Reading the report

- **Prob**: the estimated chance the pick wins, after removing the vig.
- **Edge**: Prob minus the per-pick break-even of the reference lineup (shown at the top).
  Positive means the pick beats break-even for that lineup. For `--bonus`, break-even is still
  calculated as a regular cash entry, since a free entry never loses money.
- **Matchup**: the two teams in the pick's game, listed alphabetically (e.g. `CHI vs NE`), so it
  doesn't show which team is home. Best slips show it too, alongside the sport.
- **Books**: each book's probability. *books differ* flags a gap of 3 percentage points or more.
- **Notes**: *same game* marks a pick from a game already listed higher up. It's shown, but
  never put in the same lineup. *taco (modelled)* marks an estimated promo line (see below).
- **Best slips**: the top lineup for each type and size, sorted by EV.
- **Unpriced lines**: PrizePicks lines skipped and why. *Show lines* in the app, or `-v` on the CLI,
  lists them.
- **Warnings** include a book that has games in the window but no player props posted yet. Books
  often post the next day's props in the morning, so a league priced by one book only is usually
  this, not a problem with the tool.

## The command line

The CLI prints the same report in the terminal. It needs no Docker.

### Setup

#### Requirements

- **Python 3.11 or newer** (developed on 3.14).
- **Linux, macOS, or Windows via WSL.** `./getOdds` is a bash script. On native Windows, run
  `python -m ppopt.cli` with `src` on `PYTHONPATH` instead.
- **A US network location where FanDuel and DraftKings load normally** (no VPN). Both block some
  regions. Odds are read from their New Jersey hosts by default (`"state"` in `books.json`).
- **A browser logged into PrizePicks**, only if the board fetch fails and you need to save one by hand
  (see above).

#### Install

```bash
git clone https://github.com/jakedlr/lineup-optimizer.git
cd lineup-optimizer
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest            # optional: check everything works
```

### Usage

```bash
./getOdds
```

It fetches the PrizePicks board itself, from PrizePicks' partner feed. If that fails, it says why
and how to save the board from your browser instead; then pass it with
`./getOdds --pp-file samples/projections.json`.

#### Options

**Data**

| Option | Default | Meaning |
|---|---|---|
| `--pp-file PATH` | – | Use a board saved from your browser instead of fetching one (the fallback) |
| `--sports LIST` | `NFL,NBA,NHL,MLB` | Comma-separated leagues |
| `--hours N` | `24` | Only games starting within the next N hours |
| `--no-cache` | off | Ignore cached odds (cached for 1 minute in `.cache/`) and fetch fresh |

**Pricing**

| Option | Default | Meaning |
|---|---|---|
| `--stake N` | `10` | Entry amount in dollars. EV is shown in dollars and as a % of this |
| `--devig METHOD` | `worst` | How the vig is removed: `worst` prices each leg under all four methods and keeps its lowest win probability; or one of `multiplicative`, `additive`, `power`, `shin` |
| `--payouts PATH` | `payouts.json` | Use a different payout table |

**Promotions.** Only one kind can be used per run, and combining them is an error.

| Option | Meaning |
|---|---|
| `--bonus` | Free/bonus entry: your stake isn't returned, so a win pays only the profit. Power lineups only (see below) |
| `--boost X` | Lineup payout boost, e.g. `--boost 1.4` turns a 6x payout into 8x |
| `--promoLeg SPORT GAME PLAYER PICK` | Add a promo pick by hand, e.g. one only shown in the mobile app. Repeatable; `--promo-leg` also works |
| `--no-promos` | Ignore promo lines that appear in the PrizePicks feed (e.g. tacos) |

**Output**

| Option | Default | Meaning |
|---|---|---|
| `--type power\|flex` | both | Only show this lineup type |
| `--size 2-6` | all | Only show this lineup size |
| `--ref-slip TYPEN` | lowest break-even | Lineup whose break-even sets each pick's *edge*, e.g. `flex6`, `power2` |
| `--top N` | `25` | Number of picks to list |
| `--json` | off | Machine-readable output |
| `-v` | off | List every PrizePicks line that couldn't be priced, and why |

#### Examples

```bash
# Tonight's NBA only, as 5-pick Flex
./getOdds --pp-file samples/projections.json --sports NBA --hours 8 --type flex --size 5

# A $20 boosted lineup
./getOdds --pp-file samples/projections.json --stake 20 --boost 1.4

# A $5 free entry
./getOdds --pp-file samples/projections.json --stake 5 --bonus

# A mobile-only promo, entered by hand
./getOdds --pp-file samples/projections.json \
  --promoLeg "NFL" "CHI vs NE" "Caleb Williams" "Over 215.5 Pass Yards"
```

`GAME` accepts abbreviations or names in either order (`CHI vs NE`, `NE @ CHI`,
`Bears - Patriots`). `PICK` is `Over|Under <line> <stat>`, using PrizePicks' stat names
(`More`/`Less` work too).

## Stack

| Piece | Why it was chosen |
|---|---|
| **Python 3.11+** | Readable, ubiquitous, and the standard library covers all of the maths (no NumPy/SciPy needed). |
| **[Scrapling](https://github.com/D4Vinci/Scrapling)** | Fetches the sportsbooks' internal JSON feeds with browser-like TLS fingerprints, which plain `requests` gets blocked on. |
| **Sportsbooks' internal JSON feeds** (FanDuel, DraftKings) | Free and detailed, and far more stable than scraping web pages. FanDuel's prop prices are widely seen as sharp. Using two books adds a cross-check. A paid odds API was considered and set aside on cost. |
| **PrizePicks partner feed** | The same projections JSON the PrizePicks website uses (line types, allowed sides, promo lines), served from PrizePicks' partner endpoint, which isn't behind the website feed's bot protection ([ADR 0002](docs/adr/0002-board-from-partner-feed.md)). |
| **argparse** | Standard-library CLI parsing, with built-in support for mutually exclusive options (used for promotions). |
| **pytest** | Simple tests. All maths was written test-first, and the scrapers are tested against saved real responses in `tests/fixtures/`, so the suite runs offline. |
| **FastAPI + React (Vite)** | The app: a thin HTTP layer over the same engine as the CLI, and a single page that streams run progress. Shipped as one Docker image ([ADR 0001](docs/adr/0001-web-app-single-container.md)). |
| **JSON config files** | Payouts, stat names, team names and book markets change over time. Keeping them in editable files means most fixes need no code changes. |

## Decisions and their trade-offs

These are deliberate choices, not oversights:

- **One pick per game per lineup.** Picks from the same game are correlated, which the EV maths
  doesn't model, so lineups never contain two.
- **Two-sided prices only.** A one-sided price (e.g. "250+ yards") hides how much vig it carries,
  so it's never used.
- **Exact line matches only.** If PrizePicks says 246.5 and the book says 243.5, the line is
  skipped rather than guessed. The only exception is promo lines (below).
- **Half-point lines only.** Whole-number lines can push, which shrinks the lineup at a lower
  payout. That's complex enough to leave out, so they're skipped.
- **Standard lines only.** Goblins, demons and multi-player combos are excluded.
- **One side per line.** Each line is listed on its more likely side, or on the only side
  PrizePicks allows for over-only lines.
- **Books are averaged.** A pick's probability is the average across the books that price that
  exact line. Disagreement is shown, but a pick is never dropped for it.
- **Bonus entries are Power-only.** PrizePicks pays Flex lineups on bonus entries with a
  different, undocumented structure that's believed to be worse for the player, so Flex is
  not considered with `--bonus`.
- **Boosts multiply the profit.** A boost of X turns payout `m` into `1 + X × (m − 1)`.
  On Flex lineups, only levels paying more than 1x are boosted.
- **One promotion per lineup.** PrizePicks allows one, so `--bonus`, `--boost` and `--promoLeg`
  can't be combined. Feed promos are switched off when `--bonus` or `--boost` is used, and a
  lineup holds at most one promo pick.
- **Feed promos are on by default.** Taco and other promo lines in the PrizePicks feed are used
  at their discounted line unless you pass `--no-promos`.
- **Promo lines are estimated.** A discounted line (e.g. 215.5 when the books say 246.5) has no
  matching book price, so its probability is estimated from the book's main line using a
  standard distribution for that stat: Poisson for small counts like rebounds, and a normal
  curve for yards and points. The spread assumed for each normal stat is a judgment call,
  set in `stats.json` (`cv`). These picks are labelled *(modelled)*.
- **Insurance/refund promos aren't supported** yet.

## Configuration files

To change any of these without touching the originals, put an edited copy in `config/`. It's used
instead of the built-in file, by the app (mounted read-only) and the CLI, from the next run. Files
there are ignored by git.

| File | What it holds | When to edit |
|---|---|---|
| `platforms.json` | The platforms the engine knows, and the payout model and table each uses | Rarely; PrizePicks is the only one so far |
| `payouts.json` | Power/Flex multipliers by lineup size and number of hits | When PrizePicks changes payouts. Check against the app periodically |
| `stats.json` | PrizePicks stat names → internal stats, and each stat's promo model | To support a new stat, or tune a promo spread (`cv`) |
| `books.json` | Each book's market names → internal stats, and the regional host (`state`) | When a book renames a market or you add a stat |
| `teams.json` | Team abbreviations, names and nicknames | When a team relocates or renames |
| `aliases.json` | Player names that differ between PrizePicks and the books | When `-v` shows a player as *no book market* who clearly exists |

## Limitations

- The sportsbooks' and PrizePicks' internal feeds are undocumented and can change without
  notice. When one changes, usually only that book's file in `src/ppopt/sources/` needs updating.
  Automated access to these sites is likely against their terms of service.
- FanDuel coverage is narrower for NHL and MLB. Only markets seen and verified so far are mapped.
- Estimates are only as good as the sportsbooks' prices and the assumptions above.

## References

Agent skills from these repos were used to plan, design and build this project with
[Claude Code](https://claude.com/claude-code). `CLAUDE.md` tells future sessions which to use for what.

| Skills | Repo | Used for | Install |
|---|---|---|---|
| `domain-modeling`, `grilling` (`/grill-me`, `/grill-with-docs`), `writing-for-agents` | [mattpocock/skills](https://github.com/mattpocock/skills) (Matt Pocock) | The glossary and ADR, stress-testing the web app plan, and `CLAUDE.md` | `/plugin install mattpocock-skills@claude-plugins-official` |
| `design-taste-frontend` | [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) | The app's visual style (achromatic ledger), its review and the measured checks | `/plugin marketplace add Leonxlnx/taste-skill`, then `/plugin install taste-skill@taste-skill` |
| `emil-design-eng` and the rest of the set | [emilkowalski/skills](https://github.com/emilkowalski/skills) (Emil Kowalski) | Motion and interaction: press feedback, easing, what not to animate | `npx skills@latest add emilkowalski/skills -g` |

## Development

```bash
make test     # Python (pytest) and web (Vitest) unit tests
make e2e      # Playwright against a separate container on port 8001 with canned odds, a canned board and a stand-in ntfy (:8002)
make up       # rebuild and restart the app on port 8000
```

The web tests need Node (LTS) and `npm ci` in `web/`; the e2e suite also needs
`npx playwright install chromium` there once. For UI work, `npm run dev` in `web/` serves the page
with hot reload and proxies `/api` to the app on port 8000.

`CLAUDE.md` has the conventions and skills for working on this with Claude Code. `DESIGN.md` has the engine's design, `docs/adr/` the architecture decisions, and `docs/sprints.md`
the web app's build log. Engine code is in `src/ppopt/`: `odds.py` (vig removal), `payouts.py`
(EV maths), `slips.py` (lineup building), `promo_model.py` (promo estimates),
`matching.py`/`pricing.py` (joining PrizePicks to the books), `sources/` (data fetching),
`progress.py` (run progress), `cli.py` (the CLI and the shared `report_for`) and `web.py` (the
HTTP API). The page is in `web/src/`.
