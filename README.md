# Lineup EV Optimizer

Finds the picks with the best expected value (EV) on pick'em platforms by comparing them against what the
big sportsbooks think will happen, then builds the best lineups from them. Press **Run** and see which platform
has the best slip: it fetches the boards and the odds itself. A command-line version does the same.

| Platform | Leagues | Board | How it pays |
|---|---|---|---|
| **PrizePicks** | NFL, NBA, NHL, MLB | fetched, or uploaded if that fails | a fixed table by lineup size and hits |
| **Sleeper** | NBA, NHL | fetched | each pick has its own multiplier (e.g. 1.78x), and the lineup pays their product, adjusted for size |
| **Underdog** (Champions) | NFL, NBA, NHL, MLB | fetched | a table by lineup size and misses, times a modifier per pick (e.g. 1.06x). Not guaranteed, so its EV is **estimated** |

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

Open <http://localhost:8000>. Stop it with `docker compose down`. Your saved boards survive restarts;
they live in a Docker volume. To use another port: `PPOPT_PORT=8080 docker compose up -d`.

The app runs on your own machine on purpose: the sportsbooks only answer requests from a US
connection, so it can't be hosted for you.

## Using the app

The page reads top to bottom: the setup (**Run settings**, **Phone alerts**), then Run, then the **Overview** of the
platforms, then the one that's open. On a phone, Run and the *Auto runs* switch also stay in a bar at the foot of the
screen.

1. **Pick your settings** in **Run settings**: platforms, leagues and stake, and under *Advanced* hours ahead, the devig
   method (worst case of the four by default), which slip the edge is measured against, and how many legs to
   list. *Fresh odds*, beside Run, skips the 1-minute odds cache for one run.
2. **Choose a promo**, if you have one, in the **Promos** of the platform it's for: a bonus (free) entry, a payout boost, or
   promo legs picked from the board (search a player, choose the stat, set Over/Under, the discounted line and, where picks
   have multipliers, what it pays). Each platform holds its own, so a Sleeper boost and an Underdog bonus entry can go in
   one run. Promo lines already in a feed, such as PrizePicks' tacos and Sleeper's free picks, are included unless you
   untick them.
3. **Run.** A progress bar under Run shows the boards being fetched and the requests to the sportsbooks as they go
   (usually about 20 seconds for all three platforms, a few when the odds are cached). The odds are asked for once, however many platforms.
4. **Read the overview.** Each platform has a row with its best slip and that slip's EV, best first. One that
   couldn't be read, or had nothing to price, comes last and says why; the others still show their results.
5. **Open a platform** by its row: its promos, its board, **Best Slips**, **Top Legs** and anything **Unpriced**. The
   best one is open after a run unless you chose another. On a phone it takes the overview's place, with
   *All platforms* to go back. A platform added in an update stays off if you'd already saved your own choice of
   platforms: switch it on in *Run settings*. The open platform is in the address (`#sleeper`), so reload and the back button work.

**Boards fetch themselves.** Every run fetches each platform's board first (or reuses one fetched in the last
minute), and opening the page fetches PrizePicks' if there's none yet or it's over 30 minutes old, for picking promo
legs (another platform's is fetched once you choose *Promo legs* there). If a fetch fails, a run you start uses that platform's last saved board and says so; an auto run leaves the platform out. For PrizePicks, *Board fetch
failing? Upload one instead* lets you drop in one saved from your browser (below).

The slip type and size filters and the number of legs change the view without running again.
*Download JSON* saves the whole report. Run settings (platforms, leagues, stake, hours, devig, reference slip) are
saved in the app, so every browser and every auto run uses the same ones; the number of legs, the slip
filters, notifications and the theme are remembered per browser. Promos and *Fresh odds* are never
saved, since they apply to one entry. The theme follows your system, or pick Light or Dark at the foot of the page.

**Auto runs.** Switch on *Auto runs* next to Run and the app runs by itself at :00, :15, :30 and :45,
with or without the page open, using the saved run settings (feed promos included, no other
promos). It stays on across restarts while the container is up. A quarter hour that finds a run
already going is skipped. If no platform's board can be fetched, auto runs switch themselves off and the page
says why. The page always opens on the latest run's report, labelled *Auto run · 14:15* or
*Run · 14:08*, and an open page follows an auto run as it happens.

**Phone alerts.** Install the [ntfy](https://ntfy.sh) app, open **Phone alerts**, press *Random* for a
hard-to-guess topic (anyone who knows a public topic's name can read and post to it), and subscribe to
it in the app (*Send test* checks it arrives). Every auto run then pushes its six best legs (one per
game) to your phone, each on the platform where its edge is best, by name. It's loud only when it matters: **High**
(priority 4, default 3+ games with a leg at +1.0% edge or better) or **Medium** (priority 3, +0.5%), each adjustable and
switchable. Legs count towards a tier one platform at a time, since a slip lives on one, and the title says which one has something new:
`HIGH · 4 legs on Sleeper ≥ +1.0% · 14:15`. A platform with something new at Medium, when another takes the title with High, is
named in the last line. The legs listed may be on another platform, where they're better still: the page has each
platform's own list. When no tier is met, or no platform has a new leg since its last alert, it arrives
silently at priority 1. When no platform's board can be fetched, switching auto runs off, it alerts at priority 4. *Check* says whether a topic looks
unused, has recent messages, or is reserved; *Alert times in* sets the time zone of alert titles (the
browser's, at first), and *Server and token* points at a self-hosted or protected topic.

## How it works

Pick'em platforms don't show odds. They just offer lines, like *Caleb Williams over/under 246.5 pass
yards*. Sportsbooks such as FanDuel and DraftKings price those same lines (e.g. Over −111 /
Under −113), and those prices reveal how likely each outcome is. This tool uses that:

1. **Get each platform's board.** It reads every upcoming standard line in the leagues you choose.
2. **Get the sportsbook prices.** It fetches matching player props from FanDuel and DraftKings.
3. **Remove the bookmaker's cut ("vig").** Sportsbook prices on both sides always add up to more
   than 100%. That extra is their margin. Removing it leaves a fair probability for each side.
   Only lines priced on **both** sides are used, because a one-sided price hides how much margin
   is baked in.
4. **Score each pick.** Every line gets a win probability (averaged across books) and
   an *edge*: how far that probability is above what you need to break even.
5. **Build lineups.** Using the platform's own payouts, it finds the highest-EV lineup of each type
   (Power and Flex; Sleeper calls Power *Max*, Underdog *Standard*) for every size, using **at most one pick per game** so that picks don't influence
   each other.

Promos are supported too, one per platform: free/bonus entries, payout boosts, and discounted "promo" lines
such as tacos and free picks. Where a platform's exact rule hasn't been checked, the result says *Rule not confirmed* and what
was assumed.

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
- **Pays** (Sleeper, Underdog): what the pick multiplies the payout by. A likely pick at a low multiplier can be worth less than
  an unlikely one at a high multiplier, so picks are ranked by probability × multiplier, and each has its own
  break-even.
- **Estimated** (Underdog): winners share a pool, so a win can pay less than the app shows. EV counts 95% of it. That
  figure is a guess, and a few points' difference can turn a profitable slip into a losing one: see `payout_factor`
  under [Configuration files](#configuration-files).
  Underdog's edges are against a pick that pays 1x, adjusted for each pick's own modifier.
- **Matchup**: the two teams in the pick's game, listed alphabetically (e.g. `CHI vs NE`), so it
  doesn't show which team is home. Best slips show it too, alongside the sport.
- **Books**: each book's probability. *books differ* flags a gap of 3 percentage points or more.
- **Notes**: *same game* marks a pick from a game already listed higher up. It's shown, but
  never put in the same lineup. *taco (modelled)* marks an estimated promo line (see below).
- **Best slips**: the top lineup for each type and size, sorted by EV. In the app, one above +25% of the stake with no promo
  is marked *Unusually high*: check its payout in the app, as a payout that changed is likelier than a find that good.
- **Unpriced lines**: the platform's lines skipped and why. *Show lines* in the app, or `-v` on the CLI,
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

It prices PrizePicks unless you choose platforms with `--platform`, and fetches the boards itself. If PrizePicks' fails, it says why
and how to save the board from your browser instead; then pass it with
`./getOdds --pp-file samples/projections.json`.

#### Options

**Data**

| Option | Default | Meaning |
|---|---|---|
| `--platform ID` | `prizepicks` | Platform to price: `prizepicks`, `sleeper` or `underdog`. Repeat it to compare them |
| `--board PLATFORM=PATH` | – | Read a platform's board from a saved file instead of fetching it. Repeatable |
| `--pp-file PATH` | – | The same as `--board prizepicks=PATH`: use a board saved from your browser instead of fetching one (the fallback) |
| `--sports LIST` | `NFL,NBA,NHL,MLB` | Comma-separated leagues |
| `--hours N` | `24` | Only games starting within the next N hours |
| `--no-cache` | off | Ignore cached odds (cached for 1 minute in `.cache/`) and fetch fresh |

**Pricing**

| Option | Default | Meaning |
|---|---|---|
| `--stake N` | `10` | Entry amount in dollars. EV is shown in dollars and as a % of this |
| `--devig METHOD` | `worst` | How the vig is removed: `worst` prices each leg under all four methods and keeps its lowest win probability; or one of `multiplicative`, `additive`, `power`, `shin` |
| `--payouts PATH` | `payouts.json` | Use a different PrizePicks payout table |

**Promos.** Only one kind can be used per run, combining them is an error, and the run must price one platform
(`--platform sleeper --boost 1.25`).

| Option | Meaning |
|---|---|
| `--bonus` | Free/bonus entry: your stake isn't returned, so a win pays only the profit. Power lineups only (see below) |
| `--boost X` | Lineup payout boost, e.g. `--boost 1.4` turns a 6x payout into 8x |
| `--promoLeg SPORT GAME PLAYER PICK` | Add a promo pick by hand, e.g. one only shown in the mobile app. Repeatable; `--promo-leg` also works. On Sleeper and Underdog, end the pick with what it pays, `"Over 0.5 Points @1.78"`; left out, a usual pick's (1.78x and 1x) |
| `--no-promos` | Ignore promo lines that appear in the platforms' feeds (tacos, free picks) |

**Output**

| Option | Default | Meaning |
|---|---|---|
| `--type power\|flex` | both | Only show this lineup type (`power` is Max on Sleeper, Standard on Underdog) |
| `--size 2-8` | all | Only show this lineup size |
| `--ref-slip TYPEN` | lowest break-even | Lineup whose break-even sets each pick's *edge*, e.g. `flex6`, `power2` |
| `--top N` | `25` | Number of picks to list |
| `--json` | off | Machine-readable output |
| `-v` | off | List every line that couldn't be priced, and why |

#### Examples

```bash
# Tonight's NBA only, as 5-pick Flex
./getOdds --pp-file samples/projections.json --sports NBA --hours 8 --type flex --size 5

# PrizePicks and Sleeper compared, tonight's NBA
./getOdds --platform prizepicks --platform sleeper --sports NBA

# A $20 boosted lineup
./getOdds --pp-file samples/projections.json --stake 20 --boost 1.4

# A $5 free entry
./getOdds --pp-file samples/projections.json --stake 5 --bonus

# A mobile-only promo, entered by hand
./getOdds --pp-file samples/projections.json \
  --promoLeg "NFL" "CHI vs NE" "Caleb Williams" "Over 215.5 Pass Yards"
```

`GAME` accepts abbreviations or names in either order (`CHI vs NE`, `NE @ CHI`,
`Bears - Patriots`). `PICK` is `Over|Under <line> <stat>`, using the stat names shown in the report
(`More`/`Less` work too).

## Stack

| Piece | Why it was chosen |
|---|---|
| **Python 3.11+** | Readable, ubiquitous, and the standard library covers all of the maths (no NumPy/SciPy needed). |
| **[Scrapling](https://github.com/D4Vinci/Scrapling)** | Fetches the sportsbooks' internal JSON feeds with browser-like TLS fingerprints, which plain `requests` gets blocked on. |
| **Sportsbooks' internal JSON feeds** (FanDuel, DraftKings) | Free and detailed, and far more stable than scraping web pages. FanDuel's prop prices are widely seen as sharp. Using two books adds a cross-check. A paid odds API was considered and set aside on cost. |
| **Sleeper's public feed** | Its lines, pick multipliers and game times, read without an account ([ADR 0005](docs/adr/0005-no-platform-accounts.md)). |
| **Underdog's public feed** | Its lines, modifiers and game times, read without an account, one request per league. |
| **PrizePicks partner feed** | The same projections JSON the PrizePicks website uses (line types, allowed sides, promo lines), served from PrizePicks' partner endpoint, which isn't behind the website feed's bot protection ([ADR 0002](docs/adr/0002-board-from-partner-feed.md)). |
| **argparse** | Standard-library CLI parsing, with built-in support for mutually exclusive options (used for promos). |
| **pytest** | Simple tests. All maths was written test-first, and the scrapers are tested against saved real responses in `tests/fixtures/`, so the suite runs offline. |
| **FastAPI + React (Vite)** | The app: a thin HTTP layer over the same engine as the CLI, and a single page that streams run progress. Shipped as one Docker image ([ADR 0001](docs/adr/0001-web-app-single-container.md)). |
| **JSON config files** | Payouts, stat names, team names and book markets change over time. Keeping them in editable files means most fixes need no code changes. |

## Decisions and their trade-offs

These are deliberate choices, not oversights:

- **One pick per game per lineup.** Picks from the same game are correlated, which the EV maths
  doesn't model, so lineups never contain two.
- **Two-sided prices only.** A one-sided price (e.g. "250+ yards") hides how much vig it carries,
  so it's never used.
- **Exact line matches only.** If the platform says 246.5 and the book says 243.5, the line is
  skipped rather than guessed. The only exception is promo lines (below).
- **Half-point lines only.** Whole-number lines can push, which shrinks the lineup at a lower
  payout. That's complex enough to leave out, so they're skipped.
- **Standard lines only.** Goblins, demons and multi-player combos are excluded.
- **One side per line: the one worth more.** Where every pick pays alike (PrizePicks) that's the more likely side.
  Where each side has its own multiplier (Sleeper, Underdog) it's the side with the higher probability × multiplier. Lines
  offered on one side only are listed on that side.
- **Payouts are read off each app, with a date.** `platforms.json` records when they were last compared. Check a
  payout in the app before trusting an EV that looks too good.
- **Sleeper covers NBA and NHL only.** Its public NFL lines didn't match its app, and MLB hasn't been checked, so
  both are left out and the page says so.
- **Underdog's EV is an estimate.** It guarantees no payout, so EV counts 95% of what its app shows, an adjustable guess.
  Only settled entries can measure it. The multipliers on its NBA pick buttons differ from the modifiers its payouts use;
  the app uses the modifiers.
- **Books are averaged.** A pick's probability is the average across the books that price that
  exact line. Disagreement is shown, but a pick is never dropped for it.
- **Bonus entries are Power-only.** PrizePicks pays Flex lineups on bonus entries with a
  different, undocumented structure that's believed to be worse for the player, so Flex is
  not considered with `--bonus`. What Sleeper and Underdog do isn't known, so the same goes there.
- **Boosts multiply the profit.** A boost of X turns payout `m` into `1 + X × (m − 1)`.
  On Flex lineups, only levels paying more than 1x are boosted.
- **A platform's promo rules may be assumptions.** Sleeper's and Underdog's haven't been checked against a slip, bar one
  Sleeper free pick, which got no size bonus. (A promo leg's *edge* there bears the loss of that bonus.) They're priced as above and marked *Rule not confirmed*. Sleeper's terms say
  that what a boost adds, and everything a bonus entry wins, is paid as credit to be played once; EV counts it at face
  value. A run doesn't check an offer's own limits (number of picks, one sport, least payout, largest stake).
- **Sleeper's feed promos count on the over only**, at the multiplier shown: a *free pick* (a line of 0.5) or a *boosted pick*
  (a higher multiplier). Underdog's promo lines are listed as unpriced: none has been seen to learn from.
- **One promo per lineup.** PrizePicks allows one, and the same is taken to go for the others, so `--bonus`, `--boost` and `--promoLeg`
  can't be combined. Feed promos are switched off when `--bonus` or `--boost` is used, and a
  lineup holds at most one promo pick.
- **Feed promos are on by default.** Taco and other promo lines in a platform's feed are used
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
| `platforms.json` | The platforms the engine knows, the payout model and table each uses, and its promo rules | When a platform renames its slips, or after checking its payouts or a promo's rule (`"confirmed": true`) |
| `sleeper_payouts.json` | What Sleeper pays by size over its pick multipliers, and its payout caps | When Sleeper changes payouts |
| `underdog_payouts.json` | What Underdog shows by size and hits, and `payout_factor`, the share of it EV counts on | After winning entries settle: divide what they paid by what they showed. Or when Underdog changes payouts |
| `payouts.json` | PrizePicks' Power/Flex multipliers by lineup size and number of hits | When PrizePicks changes payouts. Check against the app periodically |
| `stats.json` | Each platform's stat names → internal stats, and each stat's promo model | To support a new stat, or tune a promo spread (`cv`) |
| `books.json` | Each book's market names → internal stats, and the regional host (`state`) | When a book renames a market or you add a stat |
| `teams.json` | Team abbreviations, names and nicknames | When a team relocates or renames |
| `aliases.json` | Player names that differ between the platforms and the books | When `-v` shows a player as *no book market* who clearly exists |

## Limitations

- The sportsbooks' and platforms' feeds are undocumented and can change without
  notice. When one changes, usually only that source's file in `src/ppopt/sources/` needs updating.
  Automated access to these sites is likely against their terms of service.
- Whether pick'em games like these are legal is disputed in some places, California among them. Check where you live.
- FanDuel coverage is narrower for NHL and MLB. Only markets seen and verified so far are mapped.
- Estimates are only as good as the sportsbooks' prices and the assumptions above.

## References

Agent skills from these repos were used to plan, design and build this project with
[Claude Code](https://claude.com/claude-code). `CLAUDE.md` tells future sessions which to use for what.

| Skills | Repo | Used for | Install |
|---|---|---|---|
| `domain-modeling`, `grilling` (`/grill-me`, `/grill-with-docs`), `tdd`, `code-review`, `writing-for-agents` | [mattpocock/skills](https://github.com/mattpocock/skills) (Matt Pocock) | The glossary and ADRs, stress-testing the web app plan, building test-first, the review at the end of each sprint, and `CLAUDE.md` | `/plugin install mattpocock-skills@claude-plugins-official` |
| `design-taste-frontend` | [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) | The app's visual style (achromatic ledger), its review and the measured checks | `/plugin marketplace add Leonxlnx/taste-skill`, then `/plugin install taste-skill@taste-skill` |
| `emil-design-eng`, `review-animations`, `break-ui` and the rest of the set | [emilkowalski/skills](https://github.com/emilkowalski/skills) (Emil Kowalski) | Motion and interaction: press feedback, easing, what not to animate; the worst-case data the page is tested with | `npx skills@latest add emilkowalski/skills -g` |

The page is tested in a real browser with Microsoft's [Playwright](https://playwright.dev).

## Development

```bash
make test     # Python (pytest) and web (Vitest) unit tests
make e2e      # Playwright against a separate container on port 8001 with canned odds, canned boards and a stand-in ntfy (:8002)
make up       # rebuild and restart the app on port 8000
```

The web tests need Node (LTS) and `npm ci` in `web/`; the e2e suite also needs
`npx playwright install chromium` there once. For UI work, `npm run dev` in `web/` serves the page
with hot reload and proxies `/api` to the app on port 8000.

`CLAUDE.md` has the conventions and skills for working on this with Claude Code. `DESIGN.md` has the engine's design, `docs/adr/` the architecture decisions, and `docs/sprints.md`
the web app's build log. Engine code is in `src/ppopt/`: `odds.py` (vig removal), `payouts.py`
(EV maths), `slips.py` (lineup building), `promo_model.py` (promo estimates),
`matching.py`/`pricing.py` (joining a platform to the books), `sources/` (data fetching),
`progress.py` (run progress), `boards.py` (saved boards), `runs.py` (the run in progress), `alerts.py` (phone alerts), `cli.py` (the CLI and the shared `report_for`) and `web.py` (the
HTTP API). The page is in `web/src/`.
