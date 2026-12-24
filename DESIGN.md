# Lineup EV Optimizer — Design

Fetch each pick'em platform's upcoming standard lines, price each against two-sided sportsbook
odds with the vig removed, rank legs by what they are worth, and build each
platform's best slips by EV with at most one leg per game. The odds are fetched
once for all the platforms in a run, and a platform that fails does so alone.

## Data sources

| Source | How | Fallback |
|---|---|---|
| PrizePicks | The partner feed, `partner-api.prizepicks.com/projections`, over plain HTTP: the same JSON:API board as the website's `api.prizepicks.com` feed, which DataDome protects, without that protection ([ADR 0002](docs/adr/0002-board-from-partner-feed.md)). Fetched for every run, or reused within a minute of the last fetch (Fresh odds forces a fetch); paced one at a time and retried once after a 429; never from the odds cache. | `--pp-file samples/projections.json` saved from a logged-in browser (warns if > 30 min old); the app falls back to its saved board |
| Sleeper | Its public lines feed (`api.sleeper.app`), without an account: the markets with a multiplier per side, the game picker for start times and teams, and each league's player names (kept 24 h). NBA and NHL only: the NFL feed doesn't match the app. A 403 is final, never retried ([ADR 0005](docs/adr/0005-no-platform-accounts.md)). | The app's last saved board; `--board sleeper=PATH` |
| Underdog | Its public lines feed (`api.underdogfantasy.com/v1/over_under_lines`), without an account, one request per league; the answers are joined and cut down to what is used before saving. Prediction markets are dropped; discounted and boosted lines are listed unpriced. A 403 is final. | The app's last saved board; `--board underdog=PATH` |
| FanDuel, DraftKings | Internal JSON feeds via Scrapling's impersonating `Fetcher` (no browser needed), one adapter per book. DK: one request per stat subcategory per league. FD: one request per event per props tab, only for games on a platform's board. | A failing book is a warning; the other still prices |

- Responses cached in `.cache/` for 1 minute; `--no-cache` forces fresh fetches.
- Each book is paced on its own (`pacing` in `books.json`).
- Adding a book = adding one adapter module. Adding a platform = one adapter module, its entry in `platforms.json`, and its stat names in `stats.json` ([ADR 0004](docs/adr/0004-one-engine-many-platforms.md)).

## Line eligibility

- Standard lines only (no goblins/demons/multi-player combos).
- Each line is priced on the side worth more, `p × m` (win probability × pick multiplier; `m` is 1 on PrizePicks, so there it's the likelier side), restricted to the sides offered.
- Half-point lines only (no pushes).
- Book line must match the platform's line **exactly** (player, stat, value) and have **both sides priced**.
- Player names normalized (strip accents and suffixes, lowercase) and matched exactly; `aliases.json` for exceptions.
- Stat types mapped via a hand-maintained table; unmapped stats (e.g. Fantasy Score) are skipped.
- Unmatched lines are counted; `-v` lists them.
- Defaults: NBA, NFL, MLB, NHL (`--sports`), games starting in the next 24 h (`--hours`).

## Pricing

- Devig per book: the lowest probability of four methods by default (`worst`), or one of them: `--devig multiplicative|additive|power|shin`.
- True probability = mean of per-book devigged probabilities; book disagreement (max − min) is reported.

## Payouts and EV

Three payout models (`payouts.py`), chosen per platform in `platforms.json`; verify the figures against the apps, they change.

- **Fixed table** (PrizePicks, `payouts.json`, `--payouts PATH` overrides): pays by size and hits. Slip outcome
  distribution = Poisson-binomial over leg probabilities; Flex pays per hit count.
- **Per pick** (Sleeper, `sleeper_payouts.json`): the entry is spread over combinations of the picks. Each combination
  made only of hits pays the product of its multipliers, times a weight for the size. Legs are independent, so EV is
  a sum of products of `p × m`; outcomes are enumerated only when a slip could pass the payout cap (1000x Max, 600x Flex).
- **Base table** (Underdog, `underdog_payouts.json`): pays by size and hits, times the multipliers of the picks that hit.
  Nothing is guaranteed (winners share a pool), so EV counts `payout_factor` (0.95, a guess) of it and the platform is
  marked *estimated*.
- `--stake` (default $10). EV reported in $ and % of stake.
- Cash entry: `EV = stake × (Σ P(k)·m_k − 1)`.

## Promos (all mutually exclusive — at most one per platform per run)

| Flag | Effect |
|---|---|
| `--bonus` | Free entry: stake not returned. A tier pays `(m − 1) × stake` profit if `m > 1`, otherwise 0. Losses cost nothing. **Power slips only**: PrizePicks uses a different, undocumented Flex payout structure for bonus entries (believed worse for the player), so Flex is not evaluated in bonus mode. |
| `--boost X` | Every tier with `m > 1` becomes `1 + X·(m − 1)`; tiers ≤ 1x unchanged. No cap (bet limit is handled by `--stake`). |
| `--promoLeg SPORT GAME PLAYER PICK` | Manually entered promo leg (mobile-only promos). Repeatable; at most one promo leg per slip. |

Feed promos (`is_promo` with `flash_sale_line_score`, e.g. `discount_name: taco`) are picked up automatically as promo legs at the discounted line, on by default; `--no-promos` disables them, and they are ignored (with a warning) under `--bonus`/`--boost`.

Combining more than one of these flags is an error, and so is a flag with more than one platform. The web app sends a promo per
platform (`promos: {id: promo}`), never saved.

**Where picks have multipliers**, a boost or bonus changes what each outcome is worth, so a slip's EV goes through its
outcomes (256 at most) instead of through the average payout: a payout `x` (capped, times the payout factor) is worth
`1 + X·(x − 1)` when above 1 under a boost, and `max(x − 1, 0)` on a bonus entry. The boost comes after the cap.

**Rules** sit in `platforms.json`, per platform and kind: `confirmed`, `assumed` (what it's priced as until confirmed) and
`credit` (which winnings are paid as credit; counted at face value). The page and the CLI say so beside the result.

**Sleeper's feed promos** come from `/lines/promos`: `line_discount` is a *free pick* and `over_boost` a *boosted pick*, both on
the over only and at the multiplier listed; another kind is left out. A slip with a promo pick gets no size bonus: its
weights are scaled down to add up to 1. That was seen on one Max and Flex with a free pick, and is assumed for the rest. A promo leg's edge bears that loss: it's the edge beside usual legs that just break even.
A board whose promos can't be fetched is priced without them, with a warning.

### Promo legs

```
./getOdds --promoLeg "NFL" "CHI vs NE" "Caleb Williams" "Over 215.5 Pass Yards"
```

- `--promo-leg` is an alias. `PICK` is `Over|Under <line> <stat> [@<multiplier>]` using the stat mapping. Left out, the multiplier is
  a usual pick's; PrizePicks takes none.
- `GAME` matched to book events by team abbreviations, order-insensitive; `vs`, `@`, `-` accepted.
- No matching event or no two-sided book odds → hard error (never silently dropped).
- Discounted lines rarely match a book line, so promo legs are the one exception to exact matching:
  fit a distribution to each book's main line and its devigged probability, then read the probability
  at the promo line. Average across books. Output flags these as *modelled*.
  - **Poisson** for low-count stats (rebounds, assists, strikeouts, receptions, …): solve λ.
  - **Normal** for large stats (yards, points, combos): solve the mean with σ = cv·mean, where the
    per-stat coefficient of variation is configured (an explicit modelling assumption).
- Insurance/refund promos: out of scope for now.

## Output

- **Ranked legs**, per platform: sorted by `p × m`, with edge vs. a reference slip's per-leg break-even
  (default: the slip with the lowest break-even; `--ref-slip`). Edge = `p − break-even / m`, so edges compare across platforms. (On a base table's Flex the leg's break-even is solved beside legs that just break even, as a miss pays too; legs are ranked to match.) Same-game legs are flagged, not hidden.
  Break-even is computed for a cash entry (with boost applied if given), since bonus EV is never negative.
- **Best slips**: every type and size the platform offers is evaluated (one leg per game, ≤ 1 promo leg);
  a summary of the top slip per type/size, sorted by EV. `--type`, `--size` filter.
- Table output by default; `--json` for machine output.

### Slip construction

On a base table's Flex, a miss still pays by the hits' multipliers, so ranking by `p × m` isn't enough. With a slip's
other legs fixed, a leg brings it `hit × p·m + miss × (1 − p)`, so from several starts each leg is swapped for the best
there is until nothing improves. Tests hold it to brute force on 9 games, long shots included.

The same search runs for a boost or a bonus entry wherever picks have multipliers. Those count a slip's profit, so of two
legs with the same `p × m` the longer shot is better.

Everywhere else, slip EV is symmetric and non-decreasing in every leg's `p × m`, so the optimal N-leg slip is the
top N of the per-game best legs by it. (When Sleeper's payout cap bites, a slip of shorter
shots can be better, so the search above runs then too. It came within 5% of the stake of the best on 20 boards of nothing but
long shots; real slips stay far under the cap.) With promo legs: evaluate the no-promo slip and, for each promo
leg, the slip that includes it plus the top N−1 per-game best non-promo legs from other games.

## Code layout

```
getOdds                 executable wrapper
platforms.json          the platforms: payout model and table per platform
payouts.json            PrizePicks' payout multipliers
sleeper_payouts.json    Sleeper's weights by size, and its payout caps
underdog_payouts.json   Underdog's payouts by size and hits, and the payout factor
aliases.json            player-name aliases
teams.json              team abbreviations / names / nicknames per sport
stats.json              each platform's stat names → canonical stat; promo model + cv per stat
books.json              each sportsbook's market names, regional host and pacing
config/                 edited copies of the JSON files above, used in their place
src/ppopt/
  models.py             Leg, PlatformLine, BookMarket, PromoLeg, Slip
  progress.py           a run's progress, and how long it took
  odds.py               American odds ↔ implied probability, devig methods
  payouts.py            the payout models, boost/bonus adjustment, slip EV, break-even
  slips.py              best-slip construction
  promo_model.py        distribution fitting for discounted promo lines
  matching.py           name normalization, team/stat lookup, --promoLeg parsing
  pricing.py            platform ↔ book join, per-book devig, promo pricing
  sources/              platforms.py (platform id → adapter), prizepicks.py, sleeper.py, underdog.py, fanduel.py, draftkings.py, http.py
  boards.py             the app's saved boards, one per platform
  cli.py                the CLI, and the run shared with the app (`report_for`)
  web.py, runs.py       the HTTP API; the run in progress
  alerts.py             phone alerts
web/src/                the page (React); web/e2e/ its Playwright specs
tests/                  pytest; sources tested against saved responses in tests/fixtures/
tools/probe.py          a look at a platform's live feed
```

## Risks

- Book internal feeds change without notice; scraping is likely against their ToS.
- The platforms' feeds are undocumented and could close or gain bot protection; saved boards (`--board`, and an upload for PrizePicks) are the fallback.
- Payout multipliers change; re-verify each platform's payouts file periodically. The page marks a slip above +25% of the stake with no promo, as a payout that changed is likelier than a find that good.
