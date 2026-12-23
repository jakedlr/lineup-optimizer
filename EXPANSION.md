# EXPANSION: from one platform to eight

The plan for growing this repo from PrizePicks alone to eight pick'em **platforms**. Written 2026-12-22 against commit
`b6e395b` (Sprint 12). It is the brief for a Claude Code session started in this repo.

## 0. Start here (agent)

You were pointed at this file and told to get started. Do this, in order:

1. Read `CLAUDE.md`, `GLOSSARY.md`, `docs/adr/`, the Sprint 11 and 12 entries in `docs/sprints.md`, then this whole file.
2. Check the tree is clean (this file may be untracked: commit it with step 4) and on `main`, and that `make test` and `make e2e` are green. The baseline was 649 pytest.
   If either is red before you touch anything, stop and say so.
3. Check the skills in §9 are installed. Install the missing ones from README → References.
4. Apply **Sprint 13, step 1** (the documentation updates in §10), then carry on through the sprints in §8, in order.
5. Track progress in `docs/sprints.md`, not here. This file is the plan: change it only when a probe or the user changes
   a decision, and say so in the sprint's Notes.

**Stop and ask the user** at these points only:
- after Sprint 13's probes, with the results table (some later sprints depend on them);
- before committing any new screen or major layout change: show before/after screenshots at 1440x900 and 390x844;
- when a step needs something from the user's own accounts (screenshots of a slip, a saved Betr board);
- when a probe contradicts a decision in §2.

Otherwise finish a sprint, get it reviewed, commit, push, and start the next.

**Facts vs guesses.** Facts below about other platforms came from public code, help pages and review sites, read on
2026-12-22. Sprint 13 then probed the live feeds (late 2026-12-22): what it found is tagged **[probed]** and wins over
anything else here. Payout rules are still unconfirmed. Tags:
**[probe]** confirm before relying on it · **[measured]** someone else measured it · **[official]** the platform says so.

## 1. Goal

Answer one question each evening: **which platform should I play tonight, and what slip?** One run reads every
switched-on platform's board, prices all of them against FanDuel and DraftKings once, and shows the platforms side by
side. Opening a platform shows the report the app has today.

**Platforms:** PrizePicks (today), Underdog, Sleeper, Dabble, Betr, ParlayPlay, Chalkboard, Boom. The user plays from
California, so only the products offered there matter.

**Not in scope:** placing entries, logging in to any platform, prediction markets, same-game or correlated slips, paid
odds feeds, a cross-platform comparison grid (a possible later sprint), hosting.

## 2. Decisions

All agreed with the user on 2026-12-22:

| # | Decision |
|---|---|
| 1 | PrizePicks and the seven others are **platforms**. FanDuel and DraftKings stay **sportsbooks**. |
| 2 | Where a platform pays "the guaranteed payout or a pool prize, whichever is higher", EV counts only the guaranteed payout. Underdog guarantees nothing, so its EV is marked *estimated* and uses an adjustable payout factor. |
| 3 | The tool never uses the user's accounts: no tokens, cookies or logins. Betr's board is saved from the user's browser and uploaded. |
| 4 | Platforms with no readable board get a **slip check**: type in the picks and the payout shown, get the EV. It works for any platform. No paid data. |
| 5 | Layout: an **overview** with one row per platform, opening to that platform's report. |
| 6 | Each platform holds its own promo, at most one per platform per run, never saved. |
| 7 | One run covers every switched-on platform, fetches the odds once, and carries on when one board fails. |

And from the second round, with the reason for each:

| # | Decision | Why |
|---|---|---|
| 8 | **ParlayPlay gets a board reader**, if Sprint 13's probe succeeds. If it answers with a bot challenge, it falls back to the slip check. Never solve or bypass a challenge. | Its whole board is served without a login. |
| 9 | **Auto runs** cover every switched-on platform with a fetchable board. One failing is a warning on its row; auto runs switch off only when *every* fetch fails. | One flaky platform shouldn't stop the rest. |
| 10 | **Alerts** list each leg once, on the platform where its edge is best, and name it. An alert tier counts qualifying legs *on one platform*, because a slip lives on one platform. | Otherwise three legs on three platforms would alert as a slip nobody can play. |
| 11 | One stake is shared by all platforms. | Keeps EVs comparable. |
| 12 | The app's title becomes **Lineup EV Optimizer**. The package stays `ppopt`; the CLI stays `./getOdds` and defaults to PrizePicks. | Renaming code buys nothing. |
| 13 | Sprint order as in §8: cheapest certain wins first (Sleeper, Dabble), Underdog's estimate after. | |
| 14 | Tests go at the six seams in §7. | They match how the tests are organised today, and the user has confirmed them, so `tdd` needn't ask again. |
| 15 | The session works through the sprints on its own, committing and pushing to `main` after each, and stops only at the points in §0. | The user wants to point a session at this file and have it start. |

**Respect the existing structure.** The user prefers his own code structure to rewrites. Extend modules in place, keep
names, and move code only when a second platform needs it.

## 3. What's known per platform

| Platform | California product | Board | Payout model | Sprint |
|---|---|---|---|---|
| PrizePicks | Player Picks | partner feed (today) | fixed table | 13 |
| Sleeper | PicksVS | public feed [probed] | per-pick, guaranteed | 14 |
| Dabble | All-In / Hedge | **blocked: 403 [probed]** | fixed table | 15 |
| Underdog | Pick'em Champions | public feed [probed] | per-pick on a base table, estimated | 16 |
| ParlayPlay | Rumble | public feed [probed] | per-pick, guaranteed | 17 |
| Chalkboard | Showdowns | none | per-pick, guaranteed; typed in | 18 |
| Boom | Pick 'Em Royale | none | typed in | 18 |
| Betr | Perfect / Dynamic | uploaded | fixed table | 19 |

Payout models are defined in §5.

### Sleeper
- **Board** (GET, no login) [measured, 2026-12-22]:
  `https://api.sleeper.app/lines/available?dynamic=true&include_preseason=true&enable_one_sided_lines=true`.
  All sports, about 6 MB, no pages. Promos: `/lines/promos?enable_one_sided_lines=true`.
- **Names:** lines carry only `subject_id`. Join on `/v1/players/{sport}` (about 8 MB: cache for a day, apart from the
  odds cache). Games: `/scores/lines_game_picker`.
- **Shape:** a list of markets, each with `options[]`, one per side: `sport`, `game_id`, `game_status`, `subject_id`,
  `subject_team`, `wager_type`, `line_type` (`normal`, `alt_…`, `line_promotion`), `outcome` (`over`/`under`),
  `outcome_value`, `payout_multiplier` (a decimal string per side), `status`.
- **Start times exist** [probed]: lines carry none, but every NBA and NFL game on the board was in the game picker with
  `start_time` in epoch milliseconds. Join on `game_id`. Teams are `metadata.home_team` / `away_team`: a string for NFL,
  an object with `team` for NBA. §4's *Lines with no start time* is only a fallback for a game missing from the picker.
- **[probed]** 4,178 markets, 7.4 MB; players 2.6 MB (NBA) and 14.7 MB (NFL), no id missing. 245 NBA and NFL markets
  offer one side only. The two sides' inverse multipliers sum to 1.12 on average: an even pick pays about 1.78, so it
  needs 56.2% to break even before any slip factor. The 21 `interceptions` lines were all quarterbacks' that night.
- **Promos** [probed]: `/lines/promos` pairs each promo with its ordinary line; `metadata.promotion_type`, on each of
  its `options` (the market has none), was
  `line_discount` (over 0.5 yards at 1.78) or `over_boost` (same line, over raised to 2.00), so a promo can change the
  multiplier rather than the line. The ordinary twin has empty `metadata`. A `line_discount` lists
  an under 0.5 too: only its over is the promo.
- **Payout:** Max pays the product of the pick multipliers. Flex with one miss allowed splits the entry evenly over
  every (n−1)-pick combination [measured: 2.775 predicted, 2.78 paid]. The same source saw whole-slip payouts 2–8% under
  the plain product, so apply `slip_factor` 0.95 until Sprint 13 measures it [probe].
- **Consequence:** a Flex slip's EV is the average of its smaller Max slips' EVs, so (apart from the 1.25x minimum) it
  never beats the best of them. Show Flex for its lower variance; don't expect it to top the list.
- **Rules** [official]: 2–8 picks, more than one team, $500 most in Regular pools, $1 in Beginner/Intermediate.
- **Stats:** NBA `points, rebounds, assists, threes_made, pts_reb_ast, points_and_rebounds, points_and_assists,
  rebounds_and_assists, blocks_and_steals, steals, blocks`; NFL `passing_yards, pass_completions, passing_attempts,
  passing_touchdowns, interceptions, rushing_yards, rushing_attempts, receptions, receiving_yards,
  rushing_and_receiving_yards`; MLB `hits, total_bases, home_runs, rbis, runs, singles, doubles, stolen_bases,
  bat_walks, hits_runs_rbis, strike_outs, outs, hits_allowed, earned_runs, walks`; NHL `goals, shots, saves,
  blocked_shots, powerplay_points` [probe NHL]. **Trap:** NFL `interceptions` is also used for defenders.

### Dabble
- **Blocked** [probed]: the first request ever made, `/competitions/active/`, answered 403 with Cloudflare's "you have been
  blocked" page. Not retried (ADR 0005). Everything below is unconfirmed; without a board, Dabble is a slip check.
- **Board** (GET, no login) [measured, one source blocked by HTTP 403 after about 1,200 requests an hour], host
  `https://api.dabble.com` (`.com.au` is the Australian product: never use it):
  1. `/competitions/active/` → `data.activeCompetitions[]`: `NFL`, `NBA`, `US NHL`, `US Major League Baseball`
  2. `/competitions/{id}/sport-fixtures?exclude[]=markets&exclude[]=selections&exclude[]=prices` → `data[]`
  3. `/sportfixtures/details/{fixtureId}?filter=dfs-enabled` → `data`, one request per game
- **Pacing:** one at a time, only games in the window, at most 15 a run and 300 an hour, `ETag` honoured. A 403 ends
  Dabble's fetch for the run and is not retried.
- **Shape:** `playerProps[]` has one row per side: `playerName`, `teamAbbreviation`, `stats` (a list; sort and join for
  combos), `value`, `lineType`, `isOptimal`, `marketId`, `selectionId`. `prices[]` joins on **(marketId, selectionId)**;
  selection ids repeat between markets. No price row means that side isn't offered.
- **`price` is not the payout.** It is close to fair odds. Lines with both sides at 1.88 or more pay the flat table
  [measured]. Any other line shows a per-pick badge in the app that the feed doesn't carry, so leave it unpriced with
  the reason "adjusted pick".
- **Payout** [third party]: All-In 2–6 = 3 / 6 / 10 / 20 / 35. One source says 40 for six [probe]. Hedge by misses:
  3 = 2.5 / 1.25; 4 = 5 / 1.5; 5 = 10 / 1.5 / 0.4; 6 = 25 / 1.5 / 0.4.
- **Stats:** NBA `points, rebounds, assists, three-made, steals, blocks, turnovers`; NFL `passing-yards,
  passing-attempts, passing-completions, passing-touchdowns, interceptions, rushing-yards, rushing-attempts, receptions,
  receiving-yards`; NHL and MLB [probe].

### Underdog
- **Board** (GET, no login) [measured], host `https://api.underdogfantasy.com`:
  - State-scoped, preferred: `/v1/lobbies/content/match_grouped_lines?sport_id=NBA&…` for match ids, then
    `/v1/lobbies/content/lines?match_id=…&match_type=Game&…`. Needs `product=fantasy`, a `product_experience_id` and
    California's `state_config_id`, read from the web app's network tab in Sprint 13 [probe].
  - Whole board, fallback: `/v1/over_under_lines?sport_id=NFL`. Up to about 33 MB for all sports. Whether it reflects
    California is unknown.
  - `beta/v5` and `beta/v6/over_under_lines` answer 426 since September 2026. Most GitHub scrapers still use them.
- **[probed]** The whole-board fallback answers: 3,721 NFL lines (10 MB) and 1,732 NBA lines (5 MB) in under a second each.
  The state-scoped route wasn't tried: it needs ids from the web app. `prediction_market` was false on every line, so
  the whole board probably isn't California's view. Two NFL lines had empty `options`: skip those. About a third of NFL lines and a fifth of NBA's offer `higher` only; `line_type` was always `balanced`.
- **Shape:** join `over_under_lines[]` → `appearances[]` → `players[]` / `games[]`; start time is `games.scheduled_at`.
  Each side in `options[]` has `choice` (`higher`/`lower`) and `payout_multiplier`.
- **Drop prediction markets:** skip lines where `over_under.prediction_market` is true. They were 335 of 485 NBA props in
  one California snapshot.
- **`payout_multiplier` is a modifier** on the base table: 1.0 is an even pick.
- **Payout** [official table; Champions unconfirmed]: Standard 2–8 = 3.5 / 6.5 / 12 / 20 / 35 / 65 / 120. Flex by
  misses: 3 = 3.25 / 1.09; 4 = 6 / 1.4 (measured as 7.2, use the published 6); 5 = 10 / 2.5; 6 = 25 / 2.6 / 0.25. Each
  is multiplied by the modifiers of the picks that **hit**.
- **Champions is a pool:** you're paid your share of the winning points, and the help pages describe one point as worth
  about a dollar. So payout ≈ stake × base × modifiers × **payout factor**. Default 0.95: a guess, editable, always
  labelled *estimated*.
- **Rules:** 2–8 picks, at least two teams, $1 least.
- **Stats:** NFL `passing_yds, passing_tds, passing_att, passing_comps, passing_ints, rushing_yds, rushing_att,
  receiving_yds, receiving_rec, rush_rec_yds`; NBA `points, rebounds, assists, three_points_made, pts_rebs_asts,
  pts_rebs, pts_asts, rebs_asts, steals, blocks, blks_stls`; MLB `hits, total_bases, home_runs, rbis, runs,
  stolen_bases, walks, batter_strikeouts, hits_runs_rbis, strikeouts, pitch_outs, hits_allowed, walks_allowed`; NHL
  [probe]. Skip `period_…` stats.

### ParlayPlay
- **Board** (GET, no login) [measured 2026-07; two other projects got 403 since]:
  `https://parlayplay.io/api/v1/crossgame/offering/`, one response of about 6 MB. Some code uses
  `/crossgame/search/?sport=…&league=…`. There is no `api.parlayplay.io`.
- **Headers:** `Accept: application/json`, `Referer: https://parlayplay.io/`, `X-Requested-With: XMLHttpRequest`,
  `X-Parlay-Request: 1`. Send no `User-Agent` of your own: it would clash with Scrapling's browser profile.
- **[probed]** Answered 200 with `players[]`, 2,407 of them, 12 MB, using the headers above. `matchPeriods` were `FG`, `H1`
  and `Q1`. `isMainLine` is per period, so filter on both. 2,224 of 3,441 NBA and NFL full-game main lines are two-sided;
  inverse prices sum to 1.11.
- **If it answers 403 or a challenge page,** stop, report it, and leave ParlayPlay on the slip check.
- **Shape:** `players[]` (older: `offerings[]`): `player.fullName`, `match.matchDate`, `match.homeTeam` / `awayTeam`
  (`teamAbbreviation`), `match.league.leagueNameShort`, `stats[]` with `challengeName` and `altLines.values[]`:
  `selectionPoints`, `decimalPriceOver`, `decimalPriceUnder` (0 = not offered), `isMainLine`, `matchPeriod`. Keep
  `FG` main lines only.
- **Stats** [probed]: NBA `Points, Rebounds, Assists, 3PT Made, Pts + Reb + Ast, Pts + Reb, Pts + Ast, Reb + Ast, Steals,
  Blocks`; NFL `Pass Yds, Pass TDs, Pass Attempts, Pass Completions, INTs Thrown, Rush Yds, Rush Attempts, Rec Yds,
  Receptions, Rush + Rec Yards`; NHL and MLB [probe].
- **Trap:** MLB `Strikeouts` means batters; pitchers are `SO (K)`.
- **Payout** [official]: a perfect Rumble entry is guaranteed stake × Target Score. That the Target Score is the product
  of the picks' multipliers is a guess [probe]. Until it's confirmed, mark ParlayPlay *estimated*. No Flex until a
  Rumble table is seen.

### Betr
- **No board without a login**, so the user saves it: at picks.betr.app, DevTools → Network → filter `graphql` → the
  `LeagueUpcomingEvents` request → Copy response → a `.json` file, one per league. Accept several files at once.
- **Refuse `.har` files and anything with request headers:** they'd contain the login token. Keep only the response body.
- **Shape:** `getUpcomingEventsV2` → event (`date`, `name`) → `teams[]` → `players[]` → `projections[]`: `type`, `key`,
  `value`, `nonRegularValue`, `allowedOptions[].outcome` (`MORE`/`LESS`), `marketStatus`, `isLive`.
- **Use `type: REGULAR` only.** In every other tier `value` is a placeholder and the payout isn't on the board.
- **Payout** [measured 2026-10, review sites differ: probe]: Perfect 2–6 = 3 / 6 / 10 / 20 / 35. **All-under slips pay
  less:** 2.75 / 5.5 / 9 / 18 / 31.5. Dynamic by misses: 2 = 2 / 0.5; 3 = 3 / 1; 4 = 6 / 1.5; 5 = 10 / 2 / 0.4;
  6 = 20 / 1.5 / 1. All-under Dynamic 5 = 9 / 1.75 / 0.25; sizes 2–4 and 6 [probe], and until known don't build all-under
  Dynamic slips of those sizes.
- **Stats:** NBA `POINTS, REBOUNDS, ASSISTS, POINTS_REBOUNDS_ASSISTS, POINTS_REBOUNDS, POINTS_ASSISTS, ASSISTS_REBOUNDS,
  THREE_POINTERS_MADE, STEALS, BLOCKS, STEALS_BLOCKS, TURNOVERS`. NFL, NHL, MLB keys [probe].

### Chalkboard and Boom
- **Chalkboard:** its board is tied to the phone app through Apple's device attestation. Don't attempt it. Straight
  slips multiply the pick prices [measured: 1.78 × 1.75 = 3.12]. A Shield (insured) 3-pick paid 2.26 / 1.2.
- **Boom:** app only, with a login. A guaranteed Royale payout isn't documented, so its slip check says so.

### Sources
Code read (never run): Rodantmat/Alphadog, tjjerome/Sportstradamus, rikko1012/grader, alexdistefano306/the-edge,
Hurteau101/DifferentOdds-API-V2, crf04/statsplus-backend, BicycleChrist/EffortScraper. Official: Sleeper's PicksVS rules
(support.sleeper.com 9047931), Underdog's payout table (help.underdogsports.com 13780101) and Champions points
(10743467), ParlayPlay's Rumble (intercom.help/parlayplay 10151975), Chalkboard's Showdowns (helps.chalkboard.io
13313693). If you borrow code rather than facts, check the repo's licence first.

## 4. Architecture

```
platforms.json ─┐
boards (≤6 fetched, 1 uploaded) ─→ PlatformLine[] per platform ─┐
                                                                 ├─→ price legs per platform ─→ slips per platform ─→ report
needs = union of every board ─→ FanDuel + DraftKings, once ─────┘
```

**A platform adapter** is one module in `src/ppopt/sources/`, shaped like `prizepicks.py`:
- `fetch(http) -> dict | list` returns the raw board, or raises `FetchError`
- `parse(payload, cfg, sports, now, hours) -> (lines, promos)`
- no pricing, no payouts, no knowledge of other platforms

`sources/platforms.py` maps a platform id to its adapter and to its entry in `platforms.json`. An uploaded-only platform
has no `fetch`; a slip-check platform has no adapter.

**`PPLine` grows, it isn't replaced.** Add `platform: str = "prizepicks"` and `multipliers: dict[str, float]` (side →
pick multiplier, default empty = 1.0 each). `Leg` gains `platform` and `multiplier: float = 1.0`. Rename `PPLine` to
`PlatformLine` in the same commit; it has few users.

**`platforms.json`** (new, overridable from `config/` like the others) holds what can change without code: id, name,
abbreviation, board kind (`fetched`, `uploaded`, `none`), payout model, native names for the slip types, payout tables,
`slip_factor` or `payout_factor`, sizes, minimum teams, bonus rule, pacing, and `checked` (the date each figure was last
compared with the app). `payouts.json` stays PrizePicks' table, so existing overrides keep working.

**`stats.json`**: add one mapping per platform beside `"prizepicks"`. `Config.pp_stat` becomes
`platform_stat(platform, sport, name)`.

**Lines with no start time** (Sleeper): match by sport, teams and date. If a sportsbook market in the window exists for
the same teams on that date, the line is in the window; otherwise it's unpriced with "no start time". Drop anything not
`pre_game`.

**Fetching:** boards in parallel, each host paced on its own through the existing `Http` views, then the odds once for
the union of needs. The rules that exist for PrizePicks (one-minute reuse, 30-minute staleness, fall back to the last
saved board with a warning) apply per platform.

**Storage:** `boards/<platform>.json` and its `.meta.json`. On start, move `board.json` to `boards/prizepicks.json`. A
`latest.json` in the old shape opens as a PrizePicks-only report.

**The report** gains one level:

```json
{"settings": {}, "timing": {}, "warnings": [],
 "platforms": [{"id": "sleeper", "name": "Sleeper", "status": "ok", "estimated": false,
                "board": {"source": "fetched", "saved_at": "…"}, "promo": null,
                "ref_slip": {}, "legs": [], "slips": [], "unmatched": {}, "unmatched_lines": [], "warnings": []}]}
```

`status` is `ok`, `failed` (with `reason`), `no_board`, or `nothing_priced`. Each entry has the fields today's report has,
so `ReportView` takes one unchanged.

**API:** `GET /api/platforms`, `GET /api/boards`, `POST /api/boards/{platform}/fetch`, `PUT /api/boards/{platform}`,
`GET /api/boards/{platform}/lines`, `POST /api/slip-check`. `RunSettings` gains `platforms` (saved) and
`promos: {platform: promo}` (per run). The page is the only client, so replace the old board routes rather than keep both.

**CLI:** `--platform sleeper` (repeatable, default `prizepicks`), `--board PLATFORM=PATH`; `--pp-file` stays as an alias.
Promo flags apply when exactly one platform is chosen; otherwise they're an error.

**Politeness and safety, for every platform:** read only; no accounts; one request at a time per host unless measured
otherwise; stop on 403 or a challenge; back off on 429; never add a proxy, a CAPTCHA solver or a forged device id. These
feeds are undocumented and automated reading is probably against the platforms' terms: README says so today and must keep
saying so.

## 5. Payout models and slip building

Write `p` for a leg's win probability and `m` for its pick multiplier.

| Model | Platforms | Payout |
|---|---|---|
| **Fixed table** | PrizePicks, Dabble, Betr | `table[size][hits]`, as today |
| **Per-pick** | Sleeper, ParlayPlay, Chalkboard | all hit: product of `m` × `slip_factor` |
| **Per-pick on a base table** | Underdog | `base[size][misses]` × product of `m` over the hits × `payout_factor` |

**Side choice changes.** With pick multipliers, play the side with the higher `p × m`, not the likelier side. Worst-case
devig still applies: take each side's lowest `p`, then compare `p × m`.

**Slip building changes.** "The most likely legs" is only right on a fixed table. In a deliberately noisy simulation on
Underdog's Flex tables it gave up 0.41–0.50 of stake on average, so this is the most important engine change.
- **Fixed table:** unchanged.
- **All legs must hit:** best leg per game by `p × m`, then the top N. This is exact.
- **Flex on a base table:** ranking by `p × m` alone lost up to 0.12 of stake. Shortlist the top 18 legs by `p × m`, then
  try every combination with one leg per game. A shortlist of 12 lost at most 0.03.
- **Sleeper Flex:** top N by `p × m`, since its EV depends only on those products.
- **Betr:** also build the best slip with at least one over, and keep whichever has the higher EV after the all-under cut.
- **Every platform:** at most one leg per game and one promo leg per slip, as today. That already satisfies "at least two
  teams".

**Edge** stays "probability minus break-even", so edges compare across platforms. The break-even is per leg:

| Model | A leg's break-even |
|---|---|
| Fixed table | the reference slip's, as today |
| Per-pick | `1 / (m × slip_factor^(1/n))`, with n the reference slip's size (default 2) |
| On a base table | the reference slip's break-even `/ m` |

Useful check values, all-hit: PrizePicks Power 57.74 / 55.03 / 56.23 / 54.93 / 54.66%; Underdog Standard before the
payout factor 53.45 / 53.58 / 53.73 / 54.93 / 55.29%; Betr all-under 60.30 / 56.65 / 57.74 / 56.10 / 56.27%.

**Promos per platform.** A boost multiplies profit and a bonus entry pays profit only, as today, unless `platforms.json`
says otherwise. Betr Bucks also pay one step lower on the table (one source) [probe]. Where the rule is unknown, offer the
promo with "rule not confirmed" beside it instead of hiding it. Platform credit is counted at face value and labelled
"paid as credit".

## 6. The page

```
Lineup EV Optimizer
[Run settings]  leagues · stake · platforms (chips)
[Phone alerts]
[Run]  Auto runs  Fresh odds
Overview   ── one row per platform, best EV first
  Sleeper      Max 3         +$0.88   fetched 2 min ago
  Dabble       All-In 5      +$0.57
  Underdog     Standard 3    +$0.11   estimated
  Betr         board is 41 min old: upload a new one
  ParlayPlay   couldn't be read: 403
  Chalkboard   Check a slip
▼ Sleeper     ── the open platform: its promo, its board, Best Slips, Top Legs, Unpriced
```

- **Overview:** each row has the platform, its best slip, that slip's EV, and a state in words. Rows with an EV first,
  best on top; then rows needing something; then slip-check rows. Order is fixed when a run ends and doesn't move while
  the next run is going.
- **Opening a row:** on desktop the detail sits below the overview; on a phone it replaces it, with Back. The open platform
  is in the URL (`#sleeper`), so reload and the back button work. The best row is open after a run unless the user chose
  another.
- **Setup:** platform chips join Run settings and are saved with them. The board strip and Promos move into the
  platform's detail, because both now belong to one platform. This changes Sprint 12's order, so get sign-off first.
- **Slip check:** a form for 2–8 picks: search a player (names from any fetched board), stat, line, side, optional pick
  multiplier; then the payout shown for a perfect entry, and optionally for one and two misses. It prices with the same
  engine and answers with EV, each pick's probability, and the lowest payout worth taking. It uses the stake and devig
  method from Run settings and is never saved.
- **Progress:** one bar as now, with the step naming the platform or sportsbook.

**Laws of UX applied** (lawsofux.com). Use these as review questions, not decoration:

| Law | Here |
|---|---|
| Hick's Law, Choice Overload | the overview offers one slip per platform; filters live one level down |
| Miller's Law, Chunking | eight rows in three groups: playable, needs something, slip check |
| Jakob's Law | list then detail, with a real back button |
| Von Restorff Effect | only the best row is emphasised |
| Law of Common Region | a platform's promo, board and report share one region |
| Doherty Threshold | opening a platform is instant: the data is already in the report |
| Fitts's Law | the whole row is the target, at least 44px tall |
| Tesler's Law | payout quirks stay in the engine; the page shows EV and a plain label |
| Postel's Law | the slip check accepts "O 24.5", "Over 24.5" and "24.5+", where "24.5+" reads as over 24.5 |

**Look and motion:** keep achromatic-ledger (`.taste-skill/direction.json`). No platform brand colours or logos: names in
ink. *Estimated* is a neutral pill, not a warning colour. No entrance animation on the overview, and no motion when rows
re-sort; a new result may fade, as now. Respect reduced motion.

## 7. How to work

**Loop: red, green, refactor.** One failing test at an agreed seam, the least code to pass it, then tidy with the suite
green. One vertical slice at a time: never write a sprint's tests all at once. Expected values come from a published
table, a recorded response or a worked example, never from re-running the code's own formula. (Matt Pocock's `tdd` skill
puts refactoring in the review stage. The user asked for red-green-refactor, so do small tidying in the loop and leave
restructuring to `code-review`.)

**Seams under test**

| Seam | Catches | Misses |
|---|---|---|
| `parse(payload, …)` per adapter, on recorded responses | shape and mapping mistakes | live drift |
| `slip_ev` and `best_slips` per payout model | EV maths, wrong legs chosen | wrong tables |
| `report_for` with canned boards and odds | platforms affecting each other | the network |
| the HTTP API through `TestClient` | settings, promos, failures, migration | the page |
| the page in Vitest with a fake API | states and wording | layout |
| the container in Playwright | layout, keyboard, phone, the whole path | live feeds |

**Oracles.** For slip building, compare with a brute force over small boards (up to 9 games) in the tests. For payouts,
use at least one real slip per platform, from the user's screenshot, as a literal.

**Fixtures.** Record responses once, trim to a few players, strip anything personal, save under `tests/fixtures/`. E2e
gets `PPOPT_BOARD_DIR`, a folder with one canned board per platform where a missing file is a failed fetch. Extend
`web/e2e/board.ts` rather than starting again.

**Scrum, sized for one person.** Each sprint is a shippable vertical slice with a goal, done criteria and a review:
1. *Planning:* write the sprint into `docs/sprints.md` with its criteria as unticked boxes. If a question remains, run
   `grilling` on it alone.
2. *Build:* the loop above.
3. *Review:* `/code-review` in a fresh subagent; fix findings test-first in a second commit, as the repo does.
4. *Retro:* two or three lines in the sprint's Notes: what surprised you, and what the next sprint should change.

**Definition of done:** `make test` and `make e2e` green; `make up` rebuilt and tried by hand; docs updated;
`docs/sprints.md` ticked; for UI work `lint.mjs` and `inspect.mjs` at 0 FAIL; committed and pushed to `main`.

**Subagents.** Use Opus 5.6 (`model: opus`) for independent work, and give each a self-contained brief that names this
file's section, the seam, and the files it may touch. Never let two edit the same file at once.

| Work | Effort |
|---|---|
| Mapping stat names, trimming fixtures, doc edits | low |
| One adapter from a recorded fixture; one page component; e2e specs | medium |
| Payout models, side choice, slip building, the report and API change | high |
| Code review of an engine or API sprint | high |
| Debugging a feed or a flaky e2e after one failed attempt | high |

Good to run in parallel: probes for different platforms; an adapter and its page state once the report shape is fixed.
Keep the platform seam (Sprint 13) and the report change (Sprint 14) in the main session.

## 8. Sprints

Numbers continue `docs/sprints.md`. Each lists its first failing tests; write the rest as you go.

### Sprint 13: the platform seam, and what's really out there
**Goal:** PrizePicks runs through the new seam with nothing visibly changed, and every guess in §3 has an answer.
1. Apply §10's documentation updates. Commit alone.
2. Write `tools/probe.py`: a few polite, unauthenticated GETs per platform, saving raw responses to `samples/` (ignored by
   git) and printing status, size, counts, distinct stat names and a few lines. Never part of a run.
3. Run it from the user's machine. Ask the user for these screenshots:
   - Sleeper, 3 picks with different multipliers: Max and Flex
   - Dabble: a 6-pick All-In payout
   - Underdog Champions, 3 picks including one that isn't 1.0x
   - ParlayPlay Rumble, 3 picks with their Target Score
   - Betr: Perfect and Dynamic with mixed sides, then all unders
4. Add `platforms.json` with PrizePicks, `sources/platforms.py`, `PlatformLine`, `Leg.platform`.
5. Update §3 here with what was found, and trim fixtures.

**First tests:** PrizePicks' report through the seam equals today's report for the fixture board; `platforms.json` rejects
an unknown payout model by name; a `config/platforms.json` override is used.
**Done when:** the suites are green with no change to the page; a results table in the sprint's Notes says for each
platform: readable or not, payout rule confirmed or not. **Stop for the user.**

### Sprint 14: Sleeper, and the overview
**Goal:** the first run that compares two platforms. The largest sprint: build it in the order below, committing each
part green.
1. Per-pick payout model, side choice by `p × m`, slip building for it.
2. Sleeper adapter with the player-name cache and *no start time* rule.
3. The report's `platforms` level, board storage per platform, both migrations, the API.
4. The overview and detail, with platform chips in Run settings. `prototype` first; sign-off from screenshots.

**First tests:** a line at over 44% × 2.30 and under 56% × 1.63 plays the over (1.012 against 0.913), though the
under is likelier; a worked 3-pick Max EV; Sleeper Flex equals the mean of its 2-pick Maxes; best slip equals brute force on 9
games; a failed Sleeper board leaves PrizePicks' entry untouched; an old `latest.json` opens; the row is reachable and
opens by keyboard; at 390px the detail replaces the overview and Back returns.
**Done when:** one run shows both platforms; either can fail alone; odds are requested once for both; two real Sleeper
slips match the app within 1% after `slip_factor`.

### Sprint 15: Dabble
**Goal:** a third platform, on a fixed table with a feed that must be asked gently.
**First tests:** prices join on (marketId, selectionId) when selection ids repeat; a line at 1.60 / 2.30 is unpriced as an
"adjusted pick"; Hedge 5 pays 10 / 1.5 / 0.4; a 403 ends the fetch without a retry; no more than 15 games are requested.
**Done when:** Dabble shows in the overview with All-In and Hedge named as in the app.

### Sprint 16: Underdog
**Goal:** the first estimated platform, honestly labelled.
**First tests:** prediction-market lines are dropped; a one-miss Flex pays only the hits' modifiers; the payout factor
scales EV and is read from config; best Flex slips are within 0.01 of stake of brute force on 9 games; the overview says
"estimated" in text, not by colour alone.
**Done when:** ten props match the Champions screen for line and modifier, or the mismatch is written in Notes and shown to
the user.

### Sprint 17: ParlayPlay
**Goal:** a fifth board, if Sprint 13 could read it. If it couldn't, do only the first test and fold it into Sprint 18.
**First tests:** a challenge page is a failed board with a plain reason; quarter and half lines are ignored; MLB
`Strikeouts` maps to batters; a price of 0 means the side isn't offered.
**Done when:** ParlayPlay is in the overview, *estimated* until a real Target Score matches.

### Sprint 18: slip check
**Goal:** Chalkboard, Boom and any one-off offer can be priced.
**First tests:** a typed 2-pick at 3.12 returns the EV worked by hand; the lowest payout worth taking is `1 / (p1 × p2)`;
a pick no sportsbook prices names that pick; two picks from one game are refused with the reason; "O 24.5", "Over 24.5"
and "24.5+" read alike.
**Done when:** a real Chalkboard slip can be priced from a phone in under a minute.

### Sprint 19: Betr by upload
**Goal:** Betr's board from the user's own browser, with no token ever stored.
**First tests:** a HAR file, or JSON holding an `authorization` header, is refused and nothing is written; two leagues'
files merge; non-REGULAR tiers are ignored; an all-under slip uses the lower table; a board over 30 minutes old warns, and
auto runs skip it.
**Done when:** the how-to is on the page and the user has done it once unaided.

### Sprint 20: a promo per platform
**Goal:** a Sleeper boost and a Dabble bonus entry priced in one run.
**First tests:** two platforms with different promos in one request; two promos on one platform are a 422; promos aren't
in saved settings; feed promos on Sleeper (`line_promotion`) become promo legs; an unconfirmed rule is labelled.
**Done when:** the promo sits in each platform's detail and the overview marks rows that have one.

### Sprint 21: auto runs and alerts across platforms
**Goal:** the phone says which platform.
**First tests:** one failed platform leaves auto runs on; all failed switches them off and alerts at priority 4; the same
leg on three platforms appears once, on its best; three qualifying legs split over three platforms don't meet a 3-leg
tier; an old `alerts_state.json` causes no false repeat.
**Done when:** a day of auto runs has passed with no platform rate-limiting the app.

### Sprint 22: polish and hardening
**Goal:** it feels like one tool.
Review the page against §6 with `design-taste-frontend`, `review-animations` and `break-ui`; run timing with all platforms
(target: under 45 s fresh); README and DESIGN read end to end; delete dead code. Then ask the user what to do with this
file: delete it, or keep it under `docs/`.

## 9. Skills and tools

| When | Use |
|---|---|
| Any engine or API code | `mattpocock-skills:tdd` |
| A bug or a feed that changed | `mattpocock-skills:diagnosing-bugs` |
| Module shape (Sprints 13, 14) | `mattpocock-skills:codebase-design` |
| A new screen before building it | `mattpocock-skills:prototype` |
| An open question | `mattpocock-skills:grilling` |
| Terms and ADRs | `mattpocock-skills:domain-modeling` |
| End of a sprint | `mattpocock-skills:code-review` |
| Layout, type, colour | `taste-skill:design-taste-frontend`, app-screen run, with its `lint.mjs` and `inspect.mjs` |
| Motion and interaction | `emil-design-eng`; `review-animations`, `mobile-native`, `break-ui`, `fix-layout-shift` as they fit |
| Layout, keyboard, phone, whole path | Microsoft's Playwright (`@playwright/test`), in `web/e2e/` |

Where taste-skill and Emil's skills disagree, `CLAUDE.md` already decides.

## 10. Documentation updates (Sprint 13, step 1)

Terms and decisions only, so the docs lead the code. Anything describing behaviour waits for the sprint that ships it.

### GLOSSARY.md
Replace these entries:

> **Leg**: A single pick on one **platform** (player, stat, line, over/under) together with its true win probability derived from **sportsbook** odds and its **pick multiplier**.
>
> **Promo**: A bonus entry, a payout boost, or promo legs. At most one kind per **platform** per run, chosen for that run and never saved.
> _Avoid_: promotion
>
> **Promo leg**: A leg on a discounted line, either found in a platform's feed or entered manually. A slip holds at most one.
>
> **Slip**: An entry on one **platform**, played as either Power (all legs must hit) or Flex (partial payouts), valued by its expected value at the chosen stake. Platforms have their own names for the two, such as Max, All-In, Perfect and Standard for Power, and Hedge and Dynamic for Flex.
>
> **Board**: A snapshot of the lines one **platform** is offering at a moment in time. A run fetches a fresh one, or reuses one fetched under a minute ago unless it asks for fresh odds; when that fetch fails, the platform's last saved board is the fallback. Lines move, so a board goes stale; legs are only ever drawn from the current board.
> _Avoid_: projections, slate
>
> **Run**: One pricing of every switched-on platform's board against the sportsbooks with the chosen settings, ending in a report or a failure. Every run recalculates; nothing about a run's result is reused. A run asks each sportsbook, once, only for markets that could price a line or promo leg on one of the boards. Only one run goes at a time; a run asked for while another is going is refused.
>
> **Run settings**: The saved choices every run starts from: platforms, leagues, stake, hours ahead, devig method and reference slip. Shared by manual and auto runs. Promos and fresh odds are per run and never part of them.
>
> **Auto run**: A run the app starts by itself on the quarter hour (:00, :15, :30, :45) while *auto runs* are switched on, whether or not the page is open. When every platform's board fetch fails, auto runs switch off.
>
> **Qualifying leg**: A leg whose edge meets an alert tier's threshold. At most one per game counts, and only legs on the same platform count together, so a count of qualifying legs is a slip that could be played.

Add:

> **Platform**: A pick'em operator whose slips the app values: PrizePicks, Underdog, Sleeper, Dabble, Betr, ParlayPlay, Chalkboard or Boom.
> _Avoid_: site, app, book, operator
>
> **Sportsbook**: A bookmaker whose two-sided odds give a leg its probability: FanDuel or DraftKings. Never a platform.
> _Avoid_: book (in anything the user reads)
>
> **Pick multiplier**: What one pick contributes to a slip's payout on platforms that price picks individually. 1.0 where every pick pays alike.
> _Avoid_: odds, price
>
> **Guaranteed payout**: What a platform pays a slip whatever other players do. Where a pool prize could pay more, only the guaranteed payout counts towards EV.
>
> **Payout factor**: The share of its nominal payout an *estimated* platform is assumed to pay, because its real payout depends on other players.
>
> **Estimated**: Said of a platform whose EV rests on a payout factor or an unconfirmed payout rule.
>
> **Edge**: A leg's win probability minus the probability at which it breaks even on its platform. Edges compare across platforms.
>
> **Overview**: The list of platforms in a report, one row each, with the platform's best slip or what it needs.
>
> **Slip check**: Pricing one slip the user types in, for platforms whose board can't be read.

*Partner feed* and *Pacing* keep their meaning. In *Alert*, "the six best legs" becomes "the six best legs, each on the
platform where its edge is best".

### ADRs
`docs/adr/0004-one-engine-many-platforms.md`:

> # One engine prices every platform
>
> The app grows from PrizePicks to eight pick'em platforms. Each platform is one adapter that turns its board into lines, plus an entry in `platforms.json` naming one of three payout models; pricing, slip building and the report are shared, and sportsbook odds are fetched once per run for all boards. A platform that fails is a warning on its row, never a failed run.
>
> EV counts only what a platform guarantees. Several platforms in California pay "the guaranteed payout or a pool prize, whichever is higher"; the pool prize depends on opponents we can't see, so it is ignored. Underdog's Champions has no guarantee, so its payout is scaled by an adjustable factor and labelled estimated.
>
> ## Considered options
>
> - **A separate tool per platform**: no shared odds fetch, and no way to compare.
> - **Modelling pool prizes**: needs other entrants' skill and pool sizes, which no platform publishes.
> - **A paid odds feed carrying the platforms' lines**: none found carries all of them, and cost had already ruled one out.

`docs/adr/0005-no-platform-accounts.md`:

> # The app never uses the user's platform accounts
>
> Betr's board needs a login, and Chalkboard's and Boom's need their phone apps. We read only what a platform serves without an account. Betr's board is uploaded from the user's own browser, and platforms that can't be read get a slip check instead. A token would tie automated requests to an account holding the user's money and promos, and a leaked one could be used to act as him.
>
> ## Consequences
>
> - Betr is never fresher than the last upload, and auto runs skip it once it is stale.
> - Uploads that contain request headers are refused, so a token can't be saved by accident.
> - A bot challenge is treated as "no". We don't solve or work around it.

### CLAUDE.md
- Title: `# Lineup EV Optimizer`.
- Intro: after the ADR 0001 sentence add "Platforms are described in `platforms.json` and ADR 0004; the expansion plan is
  `EXPANSION.md`."
- Skills: add "**Engine or API code**: `mattpocock-skills:tdd`" and "**End of a sprint**:
  `mattpocock-skills:code-review`".
- Working here: add
  - "Platform feeds are read without accounts and without getting past bot checks (ADR 0005). A 403 is an answer."
  - "Payout figures in `platforms.json` carry the date they were last checked against the app. Recheck before trusting an
    EV that looks too good."
  - "`tools/probe.py` looks at a platform's live feed. Use it before changing an adapter because a line looks missing."

### docs/sprints.md
Append to the backlog table (rows 5 and 12 are missing from it today; leave that):

| # | Goal | Done when |
|---|---|---|
| 13 | The platform seam, and probes | PrizePicks runs through the seam unchanged; every platform's feed and payout rule is confirmed or marked |
| 14 | Sleeper, and the overview | One run compares two platforms; either can fail alone |
| 15 | Dabble | All-In and Hedge slips from its feed, asked gently |
| 16 | Underdog | Champions slips, labelled estimated |
| 17 | ParlayPlay | Rumble slips from its feed, or moved to the slip check |
| 18 | Slip check | A typed slip from any platform gets an EV |
| 19 | Betr by upload | A browser-saved board prices; no token is ever stored |
| 20 | A promo per platform | Different promos on two platforms in one run |
| 21 | Auto runs and alerts across platforms | Alerts name the platform; one failure doesn't stop auto runs |
| 22 | Polish and hardening | UX review done; all platforms fresh in under 45 s |

### Later, with the sprint that ships it

| File | Change | Sprint |
|---|---|---|
| `config/README.md` | add `platforms.json` | 13 |
| `README.md` | title and intro: "pick'em platforms", with a table of the eight (board, payout, estimated or not) | 14 |
| `README.md` | "Using the app" for the overview; `--platform` and `--board` in the options | 14 |
| `README.md` | "Decisions and their trade-offs": *One side per line* becomes "the side worth more"; add guaranteed payouts only, and estimated platforms | 14 |
| `README.md` | "Limitations": platform feeds, and that California legality of these games is disputed | 14 |
| `README.md` | how to save a Betr board | 19 |
| `README.md` | promos, auto runs and alerts | 20, 21 |
| `README.md` | References: add Playwright and the skills newly used | 22 |
| `DESIGN.md` | data sources; payout models and slip construction from §5; code layout | 14, then each platform |
| `web/index.html`, the page's `h1`, alert titles | Lineup EV Optimizer | 14 |

## 11. Risks

| Risk | Answer |
|---|---|
| A feed closes or starts blocking | that platform falls back to its saved board, then to the slip check |
| A payout table is wrong, so EV is wrong | `checked` dates, one real slip per platform as a test, and *estimated* labels |
| An EV looks too good | above +25% of stake without a promo, the page says "check the payout in the app" |
| A platform moves lines after the fetch | board age on every row; the user confirms in the app before entering |
| California restricts these games further | each platform can be switched off; nothing depends on any one of them |
| The overview hides a problem | failures are rows with reasons, never missing rows |
