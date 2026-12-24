# EXPANSION: PrizePicks, then Sleeper and Underdog, then the rest

The plan for growing this repo from PrizePicks alone to several pick'em **platforms**. Written 2026-12-22 against commit
`b6e395b` (Sprint 12). It is the brief for a Claude Code session started in this repo.

**Scope, narrowed by the user on 2026-12-23:** the sprints cover **Sleeper and Underdog** only, beside PrizePicks. The
long-term goal is still every profitable lineup-style betting app; what's known about the others is kept in §12, with no
sprints and no work until the user asks.

**Status, 2026-12-23:** every sprint in §8 is built. Still open: the day of auto runs in Sprint 17. Kept for its slips checked
against the apps (§3) and its notes on later platforms (§12). Paths below are from the repo's root.

## 0. Start here (agent)

You were pointed at this file and told to get started. Do this, in order:

1. Read `CLAUDE.md`, `GLOSSARY.md`, `docs/adr/`, the last two entries in `docs/sprints.md`, then this file up to §11.
2. Check the tree is clean and on `main`, and that `make test` and `make e2e` are green. If either is red before you
   touch anything, stop and say so.
3. Check the skills in §9 are installed. Install the missing ones from README → References.
4. Carry on from the first unfinished sprint in §8, in order.
5. Track progress in `docs/sprints.md`, not here. This file is the plan: change it only when a probe or the user changes
   a decision, and say so in the sprint's Notes.

**Stop and ask the user** at these points only:
- before committing any new screen or major layout change: show before/after screenshots at 1440x900 and 390x844;
- when a step needs something from the user's own accounts (such as screenshots of a slip);
- when a probe contradicts a decision in §2.

Otherwise finish a sprint, get it reviewed, commit, push, and start the next.

**Facts vs guesses.** Facts below about other platforms came from public code, help pages and review sites, read on
2026-12-22. Sprint 13 then probed the live feeds (late 2026-12-22): what it found is tagged **[probed]** and wins over
anything else here. **[confirmed]** means a slip in the user's own app matched. Other tags:
**[probe]** confirm before relying on it · **[measured]** someone else measured it · **[official]** the platform says
so.

## 1. Goal

Answer one question each evening: **which platform should I play tonight, and what slip?** One run reads every
switched-on platform's board, prices all of them against FanDuel and DraftKings once, and shows the platforms side by
side. Opening a platform shows the report the app has today.

**Platforms:** PrizePicks (today), Sleeper, Underdog. Later: ParlayPlay, Dabble, Betr, Chalkboard, Boom (§12). The
user plays from California, so only the products offered there matter.

**Not in scope:** placing entries, logging in to any platform, prediction markets, same-game or correlated slips, paid
odds feeds, a cross-platform comparison grid (a possible later sprint), hosting, and for now every platform in §12.

## 2. Decisions

Agreed with the user on 2026-12-22, and narrowed on 2026-12-23. Those marked *later* still hold but only matter for §12:

| # | Decision |
|---|---|
| 1 | PrizePicks and the others are **platforms**. FanDuel and DraftKings stay **sportsbooks**. |
| 2 | Where a platform pays "the guaranteed payout or a pool prize, whichever is higher", EV counts only the guaranteed payout. Underdog guarantees nothing, so its EV is marked *estimated* and uses an adjustable payout factor. |
| 3 | The tool never uses the user's accounts: no tokens, cookies or logins. *Later:* Betr's board is saved from the user's browser and uploaded. |
| 4 | *Later:* platforms with no readable board get a **slip check**: type in the picks and the payout shown, get the EV. It works for any platform. No paid data. |
| 5 | Layout: an **overview** with one row per platform, opening to that platform's report. |
| 6 | Each platform holds its own promo, at most one per platform per run, never saved. |
| 7 | One run covers every switched-on platform, fetches the odds once, and carries on when one board fails. |

And from the second round, with the reason for each:

| # | Decision | Why |
|---|---|---|
| 8 | *Later:* **ParlayPlay gets a board reader**, if Sprint 13's probe succeeds. If it answers with a bot challenge, it falls back to the slip check. Never solve or bypass a challenge. | Its whole board is served without a login. |
| 9 | **Auto runs** cover every switched-on platform with a fetchable board. One failing is a warning on its row; auto runs switch off only when *every* fetch fails. | One flaky platform shouldn't stop the rest. |
| 10 | **Alerts** list each leg once, on the platform where its edge is best, and name it. An alert tier counts qualifying legs *on one platform*, because a slip lives on one platform. | Otherwise three legs on three platforms would alert as a slip nobody can play. |
| 11 | One stake is shared by all platforms. | Keeps EVs comparable. |
| 12 | The app's title becomes **Lineup EV Optimizer**. The package stays `ppopt`; the CLI stays `./getOdds` and defaults to PrizePicks. | Renaming code buys nothing. |
| 13 | Sprint order as in §8: Sleeper, whose payout is guaranteed, then Underdog's estimate. | |
| 14 | Tests go at the six seams in §7. | They match how the tests are organised today, and the user has confirmed them, so `tdd` needn't ask again. |
| 15 | The session works through the sprints on its own, committing and pushing to `main` after each, and stops only at the points in §0. | The user wants to point a session at this file and have it start. |
| 16 | Only Sleeper and Underdog get sprints for now (2026-12-23). PrizePicks stays as it is. | A smaller goal, finished sooner. |

**Respect the existing structure.** The user prefers his own code structure to rewrites. Extend modules in place, keep
names, and move code only when a second platform needs it.

## 3. What's known per platform

| Platform | California product | Board | Payout model | Sprint |
|---|---|---|---|---|
| PrizePicks | Player Picks | partner feed (today) | fixed table | 13 |
| Sleeper | PicksVS | public feed [probed] | per-pick, guaranteed; exact rule open | 14 |
| Underdog | Pick'em Champions | public feed [probed] | per-pick on a base table [confirmed], estimated | 15 |

Payout models are defined in §5.

### Sleeper
- **Board** (GET, no login) [measured, 2026-12-22]:
  `https://api.sleeper.app/lines/available?dynamic=true&include_preseason=true&enable_one_sided_lines=true`. All
  sports, about 6 MB, no pages. Promos: `/lines/promos?enable_one_sided_lines=true`.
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
  needs 56.2% to break even before any extra for size. The 21 `interceptions` lines were all quarterbacks' that night.
- **Promos** [probed]: `/lines/promos` pairs each promo with its ordinary line; `metadata.promotion_type`, on each of
  its `options` (the market has none), was `line_discount` (over 0.5 yards at 1.78) or `over_boost` (same line, over
  raised to 2.00), so a promo can change the multiplier rather than the line. The ordinary twin has empty `metadata`.
  A `line_discount` lists an under 0.5 too: only its over is the promo.
  Seen again on 2026-12-23: NBA had two `over_boost`s, 2.05 and 2.00 against 1.74 and 1.81, one of them a point higher than
  its twin, and their unders paid 1.70 and 1.74. So the under is no promo there either.
- **Promo terms** [official, 2026-12-23]: a profit boost is "a boost to the potential profit possible for the entry". What
  a boost adds, and everything a bonus entry wins, is paid as play-through credit, to be used within 30 days. No page gives
  a formula, a cap, a Flex rule or a rule on combining promos: those are in each offer.
- **Payout: partly settled.** Slips from the user's app on 2026-12-23. A and C use the feed's multipliers, the rest the
  app's. The app sometimes cuts and sometimes rounds the last digit.

  | Slip | Multipliers | Product | Max | Max / product | Flex by misses |
  |---|---|---|---|---|---|
  | A: 3 NFL, one a free pick | 2.07, 1.98, 1.78 (free) | 7.296 | 7.29 | 1.000 | 3.77 / 1.25 |
  | B: 3 NBA | 2.11, 1.85, 1.65 | 6.441 | 6.95 | 1.079 | 3.48 / 1.13 |
  | N: 3 NFL | 1.79, 1.73, 1.80 | 5.574 | 6.01 | 1.078 | 3.14 / 1.05 |
  | C: 6 NBA | 1.78, 2.10, 1.82, 1.60, 1.78, 1.75 | 33.907 | 37.97 | **1.120** | 26.62 / 2.06 / 0.41 |
  | L2: NBA ladder | 1.82, 1.78 | 3.240 | 3.23 | 1.00 | none |
  | L3 | + 1.84 | 5.961 | 6.43 | 1.079 | 3.29 / 1.10 |
  | L4 | + 1.74, the first pick's teammate | 10.372 | 11.11 | 1.071 | 6.10 / 1.52 |
  | L5 | + 1.84 | 19.084 | 21.04 | 1.102 | 10.35 / 2.06 / 0.42 |
  | L6 | + 1.83 | 34.924 | 40.30 | **1.154** | 25.24 / 2.10 / 0.42 |
  | L7 | + 1.76 | 61.467 | 72.83 | 1.185 | 45.92 / 3.34 / 0.56 |
  | L8 | + a pick the screenshot doesn't show | | 138.33 | | 87.53 / 5.62 / 0.80 |

  A second ladder, NFL, every pick from a different game, multipliers seen in the app. In order: 1.77, 1.62, 1.79, 1.86,
  1.78, 1.78, 6.09, 1.87. A 3-pick beside it (1.74, 1.84, 1.78) paid 6.15 and 3.19 / 1.06.

  | Picks | Max | Max / product | Size bonus | Flex by misses |
  |---|---|---|---|---|
  | 2 | 2.86 | 1.00 | 1.00 | none |
  | 3 | 5.54 | 1.079–1.081 | 1.08 | 2.98 / 0.99 |
  | 4 | 9.92 | 1.039–1.040 | 1.04 | 5.87 / 1.46 |
  | 5 | 19.09 | 1.123–1.124 | **1.1235** | 9.78 / 1.94 / 0.39 |
  | 6 | 33.87 | 1.120 | 1.12 | 23.94 / 1.92 / 0.38 |
  | 7 | 211.84 | 1.150 | 1.15 | 142.50 / 5.58 / 0.78 |
  | 8 | 413.36 | 1.200 | 1.20 | 279.40 / 10.37 / 1.24 |

  A third ladder, NHL, multipliers seen in the app: 1.78, 1.78, 1.81, 1.81, 1.75, 1.78, 1.78, 1.79. The sixth pick is the
  fifth's teammate and the eighth is the seventh's.

  | Picks | Max | Max / (product × size bonus) | Flex by misses |
  |---|---|---|---|
  | 3 | 6.19 | 1.00 | 3.20 / 1.07 |
  | 4 | 10.79 | 1.00 | 6.25 / 1.56 |
  | 5 | 20.40 | 1.00 | 10.30 / 2.03 / 0.41 |
  | 6 | 32.33 | 0.893 | 20.86 / 1.88 / 0.37 |
  | 7 | 59.09 | 0.893 | 38.24 / 2.98 / 0.49 |
  | 8 | 104.50 | 0.845 | 67.42 / 4.56 / 0.65 |

  - **Max = product × size bonus**, digits cut off: 1, 1.08, 1.04, 1.1235, 1.12, 1.15, 1.20 for two to eight picks. It fits
    every promo-free slip whose picks are from different games. Seven and eight rest on one such slip each. A slip with a
    free pick got no bonus.
  - **Same-game picks change the payout**, down (0.893 here) or up (1.030 on the NBA ladder). Our slips hold one leg per
    game, so they don't need it.
  - **Flex** spreads the entry over combinations. With all hit it pays the sum of `weight × mean product of the combinations
    that size`; with misses, only the combinations made of hits pay. Weights, bonuses included:

    | Picks | Weights by combination size | Known to |
    |---|---|---|
    | 3 | pairs 1.00 | exact |
    | 4 | threes 1.08 | exact |
    | 5 | threes 0.72, fours 0.19, five 0.235 | about 2%, 10%, 3% each; the tiers fit closer |
    | 6 | fours 0.593, six 0.60 | 1% |
    | 7 | fives 0.577, seven 0.624 | 1% |
    | 8 | sixes 0.625, eight 0.6455 | 1% |

    The figure the app shows for a miss is an average over which pick missed.
  - **Test passed** on a fourth ladder, seen after the numbers above were committed (`438c391`): alternate lines at 2.90,
    3.96, 3.31, 3.11, 3.72, 3.73, all different games. The first pick slid to 2.89 and then 2.88 while the slips were built;
    the app's own banner ($114.40, then $1,220.90) shows both moves.

    | Picks | Max: rule / app | Flex, all hit: rule / app | Flex, misses in the app |
    |---|---|---|---|
    | 2 | 11.48 / 11.48 | none | |
    | 3 | 40.91 / 40.91 | 11.37 / 11.37 | 3.66 |
    | 4 | 122.52 / 122.52 | 38.88 / 38.88 | 9.43 |
    | 5 | 490.67 / 490.67 | 155.31 / 155.29 | 15.72 / 2.69 |
    | 6 | capped | capped | 27.17 / 5.31 |

    For misses the rule comes out 0.3 to 1.2% above the app, even at three picks, where the rule is exact. So the gap is in how the
    app averages over which pick missed, not in the weights.
  - **Cap** [probe]: at six picks (1,824x by the rule) the app showed Max 1000x, $10,000 on $10, and Flex 600x. Whether the limit is a
    multiple or an amount isn't known. Cap Max at 1000x and Flex at 600x and say so. Ordinary slips stay far below: eight picks at
    1.78 pay about 121x.
  - **Not tested:** Flex weights at seven and eight picks, which rest on one slip each.
- **Flex** [official]: from three picks, one miss allowed; from five picks, two. Offered only when its payout is at least
  1.25x. That's a condition on the slip, not a floor on each tier: B paid 1.13 for two correct.
- **Voids** [official]: a push or a player who doesn't play drops out and the rest is regraded; a 2-pick is refunded.
- **Does the feed match the app?** [probe, 2026-12-23]
  - **NBA and NHL: yes.** Eleven NBA props, bar moves the feed's timestamps explain, and twelve of twelve NHL props.
  - **NFL: no, for every stat FanDuel and DraftKings also price.** Rushing yards, receiving yards, receptions and passing
    touchdowns: 0 of 16 matched within a minute of the screenshots. Passing yards: 0 of 4, twice. Rush + receiving touchdowns: 0 of 2.
    Lines were off by at most a yard at 14:23 and multipliers by up to 0.13; Love's passing yards by two yards at 13:41.
    Fantasy points (3) and targets (2) did match. `passing_yards` for Stroud matched on an earlier slip.
  - The cause isn't known. Ruled out: caching, a feed that is merely late, leaving out `dynamic` or adding `first_sport` / `sports[]`,
    and the `eg=15.control` / `15.treatment` test-group parameter. `lines/v1/nfl` is a 404. No public reader found sends anything else.
  - `lines/available_alt` lists alternate lines (`line_type` `alt`, higher only). Its NFL passing yards differ too: Love
    275+ is 1.90 there and 1.82 in the app.
  - **So Sleeper starts with NBA and NHL**, unless the user decides otherwise. NFL legs priced from this feed could be ones the
    app doesn't offer.
- **Promos seen** [probe]: "25% boost", three or more picks from one sport, $30 most, 4.0x least (for Sprint 16).
- **Rules** [official]: 2–8 picks, more than one team, $500 most in Regular pools, $1 in Beginner/Intermediate.
- **Stats:** NBA `points, rebounds, assists, threes_made, pts_reb_ast, points_and_rebounds, points_and_assists,
  rebounds_and_assists, blocks_and_steals, steals, blocks`; NFL `passing_yards, pass_completions, passing_attempts,
  passing_touchdowns, interceptions, rushing_yards, rushing_attempts, receptions, receiving_yards,
  rushing_and_receiving_yards`; MLB `hits, total_bases, home_runs, rbis, runs, singles, doubles, stolen_bases,
  bat_walks, hits_runs_rbis, strike_outs, outs, hits_allowed, earned_runs, walks`; NHL `goals, shots, saves,
  blocked_shots, powerplay_points` [probe NHL]. **Trap:** NFL `interceptions` is also used for defenders.

### Underdog
- **Board** (GET, no login) [measured], host `https://api.underdogfantasy.com`:
  - State-scoped, not needed so far: `/v1/lobbies/content/match_grouped_lines?sport_id=NBA&…` for match ids, then
    `/v1/lobbies/content/lines?match_id=…&match_type=Game&…`. Needs `product=fantasy`, a `product_experience_id` and
    California's `state_config_id`, visible only in the web app's own requests.
  - **Whole board, use this:** `/v1/over_under_lines?sport_id=NFL`. On 2026-12-23 three NBA picks in the user's app
    had its lines, and a payout matching its modifiers. Move to the state-scoped route only if props stop matching.
  - `beta/v5` and `beta/v6/over_under_lines` answer 426 since September 2026. Most GitHub scrapers still use them.
- **[probed]** The whole board answers: 3,721 NFL lines (10 MB) and 1,732 NBA lines (5 MB) in under a second each.
  `prediction_market` was false on every line. Two NFL lines had empty `options`: skip those. About a third of NFL lines
  and a fifth of NBA's offer `higher` only; `line_type` was always `balanced`.
- **Shape:** join `over_under_lines[]` → `appearances[]` → `players[]` / `games[]`; start time is `games.scheduled_at`.
  Each side in `options[]` has `choice` (`higher`/`lower`) and `payout_multiplier`.
- **Drop prediction markets:** skip lines where `over_under.prediction_market` is true. They were 335 of 485 NBA props
  in one California snapshot.
- **`payout_multiplier` is a modifier** on the base table: 1.0 is an even pick.
- **Payout** [confirmed, every size and tier]: Standard 2–8 = 3.5 / 6.5 / 12 / 20 / 35 / 65 / 120. Flex by misses: 3 = 3.25 / 1.09;
  4 = **7.2** / 1.4 (seen in the app; the published 6 is out of date); 5 = 10 / 2.5; 6 = 25 / 2.6 / 0.25;
  7 = 40 / 2.75 / 0.5; 8 = 80 / 3 / 1. Each is multiplied by the modifiers of the picks that **hit**.
- **Seen in the user's app** on 2026-12-23. The app cuts digits off rather than rounding, and "up to" assumes the pick
  with the lowest modifier misses.
  - Three picks with modifiers 0.91, 1.0, 1.0: Standard 5.91; Flex 2.95 / 1.09.
  - **NHL ladder, two to eight picks: all 22 figures match to the last digit** using the feed's modifiers. In order: 1.0,
    0.88, 1.08, 1.07, 1.09, 1.13, 1.06, 0.86.

    | Picks | Standard | Flex by misses |
    |---|---|---|
    | 2 | 3.08 | not offered |
    | 3 | 6.17 | 3.08 / 1.17 |
    | 4 | 12.2 | 7.32 / 1.61 |
    | 5 | 22.16 | 11.08 / 3.14 |
    | 6 | 43.83 | 31.31 / 3.70 / 0.35 |
    | 7 | 86.3 | 53.1 / 4.14 / 0.75 |
    | 8 | 137.01 | 91.34 / 3.98 / 1.50 |

  - NBA ladder, two to eight picks, all unders:

  | Picks | Added | Modifier | Standard | Flex by misses |
  |---|---|---|---|---|
  | 2 | White, Antetokounmpo | 1.05, 1.0 | 3.67 | not offered |
  | 3 | Reaves | 1.0 | 6.82 | 3.41 / 1.14 |
  | 4 | Castle | 1.0 | 12.6 | not opened |
  | 5 | Okongwu | 1.0 | 21 | 10.5 / 2.62 |
  | 6 | Miller, **White's teammate** | about 1.14 | 41.89 | 26.33 / 2.73 / 0.26 |
  | 7 | not visible, probably Jokic, **in Reaves' game** | 1.04 | 79.97 | 43.81 / 3.01 / 0.54 |
  | 8 | Brown | about 1.04 | 153.55 | 91.14 / 3.41 / 1.13 |

  - **Picks from one game can change the payout** [official: help.underdogfantasy.com 11010091], but don't always: the
    NHL ladder has four same-game pairs and no adjustment. The NBA ladder fits from six picks on only with one: about 0.88
    on Flex for White with Miller, about 0.988 on Standard for the seventh pick. These are fitted, not published. Our slips
    hold one leg per game, so they don't need it.
  - **A second NBA ladder**, two to six picks, every one from a different game: all 14 figures match to the last digit from the
    feed's modifiers (1.0, 0.91, 1.04, 1.0, 1.0, 1.05). Standard 3.18, 6.15, 11.35, 18.92, 34.78; Flex 3.07 / 1.13,
    6.81 / 1.45, 9.46 / 2.60, 24.84 / 2.83 / 0.27. So the first NBA ladder's gap comes with its same-game picks.
- **The multiplier on the app's pick buttons** is `options[].odds.fantasy.decimal` on NHL (15 of 15) [probe]. On NBA it
  wasn't, on either ladder: George's under showed 1.71x where the feed had 1.94, though the payouts used the feed's modifiers. Price
  from `payout_multiplier`; don't show the button figure until this is explained.
- **Lines** [probe]: all sixteen on the two ladders' screens match the feed, and all eight NHL modifiers.
  On NBA, five hadn't changed since, and their modifiers fit.
- **Champions is a pool:** you're paid your share of the winning points, and the help pages describe one point as worth
  about a dollar ("generally" $1). So payout ≈ stake × base × modifiers × **payout factor**. Default 0.95: a guess (the user has no settled entries to measure it with), editable, always
  labelled *estimated*. Only settled entries can measure it: what a winning entry paid over what it showed.
- **Rules:** 2–8 picks, at least two teams, $1 least.
- **Stats:** NFL `passing_yds, passing_tds, passing_att, passing_comps, passing_ints, rushing_yds, rushing_att,
  receiving_yds, receiving_rec, rush_rec_yds`; NBA `points, rebounds, assists, three_points_made, pts_rebs_asts,
  pts_rebs, pts_asts, rebs_asts, steals, blocks, blks_stls`; MLB `hits, total_bases, home_runs, rbis, runs,
  stolen_bases, walks, batter_strikeouts, hits_runs_rbis, strikeouts, pitch_outs, hits_allowed, walks_allowed`; NHL
  `shots, goals, points, assists, power_play_points, blocked_shots, plus_minus` [probed]. Skip `period_…` stats.

### Sources
Code read (never run): Rodantmat/Alphadog, tjjerome/Sportstradamus, rikko1012/grader, alexdistefano306/the-edge,
Hurteau101/DifferentOdds-API-V2, crf04/statsplus-backend, BicycleChrist/EffortScraper. Official: Sleeper's PicksVS rules
(support.sleeper.com 9047931), Underdog's payout table (help.underdogsports.com 13780101) and Champions points
(10743467), ParlayPlay's Rumble (intercom.help/parlayplay 10151975), Chalkboard's Showdowns (helps.chalkboard.io
13313693). If you borrow code rather than facts, check the repo's licence first.

## 4. Architecture

```
platforms.json ─┐
boards (one fetched per platform) ─→ PlatformLine[] per platform ─┐
                                                                  ├─→ legs, then slips, per platform ─→ report
needs = union of every board ─→ FanDuel + DraftKings, once ───────┘
```

**A platform adapter** is one module in `src/ppopt/sources/`, shaped like `prizepicks.py`:
- `fetch(http) -> dict | list` returns the raw board, or raises `FetchError`
- `parse(payload, cfg, sports, now, hours) -> (lines, promos)`
- no pricing, no payouts, no knowledge of other platforms

`sources/platforms.py` maps a platform id to its adapter and to its entry in `platforms.json`. Uploaded and
slip-check platforms (§12) come later.

**`PPLine` grows, it isn't replaced.** Add `platform: str = "prizepicks"` and `multipliers: dict[str, float]` (side →
pick multiplier, default empty = 1.0 each). `Leg` gains `platform` and `multiplier: float = 1.0`. Rename `PPLine` to
`PlatformLine` in the same commit; it has few users.

**`platforms.json`** (new, overridable from `config/` like the others) holds what can change without code: id, name,
abbreviation, board kind (`fetched`; later `uploaded` and `none`), payout model, native names for the slip types,
payout tables, `slip_factor` or `payout_factor`, sizes, minimum teams, bonus rule, pacing, and `checked` (the date
each figure was last compared with the app). `payouts.json` stays PrizePicks' table, so existing overrides keep
working.

**`stats.json`**: add one mapping per platform beside `"prizepicks"`. `Config.pp_stat` becomes
`platform_stat(platform, sport, name)`.

**Lines with no start time** (a Sleeper game missing from the game picker) are listed as unpriced with "no start
time". Every game seen so far was in the picker, so matching them to a sportsbook's game by teams and date isn't
built. Drop anything not `pre_game`.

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

`status` is `ok`, `failed` (with `reason`) or `nothing_priced`. Each entry has the fields today's report has,
so `ReportView` takes one unchanged.

**API:** the platforms come with `GET /api/options` (one request to open the page, so no `GET /api/platforms`); `GET /api/boards`, `POST /api/boards/{platform}/fetch`, `PUT /api/boards/{platform}`,
`GET /api/boards/{platform}/lines`. `RunSettings` gains `platforms` (saved) and `promos: {platform: promo}` (per run).
The page is the only client, so replace the old board routes rather than keep both.

**CLI:** `--platform sleeper` (repeatable, default `prizepicks`), `--board PLATFORM=PATH`; `--pp-file` stays as an
alias. Promo flags apply when exactly one platform is chosen; otherwise they're an error.

**Politeness and safety, for every platform:** read only; no accounts; one request at a time per host unless measured
otherwise; stop on 403 or a challenge; back off on 429; never add a proxy, a CAPTCHA solver or a forged device id.
These feeds are undocumented and automated reading is probably against the platforms' terms: README says so today and
must keep saying so.

## 5. Payout models and slip building

Write `p` for a leg's win probability and `m` for its pick multiplier.

| Model | Platforms | Payout |
|---|---|---|
| **Fixed table** | PrizePicks | `table[size][hits]`, as today |
| **Per-pick** | Sleeper | product of `m` × size bonus when all hit; Flex spreads the entry over combinations (§3) |
| **Per-pick on a base table** | Underdog | `base[size][misses]` × product of `m` over the hits × `payout_factor` |

**Side choice changes.** With pick multipliers, play the side with the higher `p × m`, not the likelier side. Worst-case
devig still applies: take each side's lowest `p`, then compare `p × m`.

**Slip building changes.** "The most likely legs" is only right on a fixed table. In a deliberately noisy simulation on
Underdog's Flex tables it gave up 0.41–0.50 of stake on average, so this is the most important engine change.
- **Fixed table:** unchanged.
- **All legs must hit:** best leg per game by `p × m`, then the top N. This is exact.
- **Flex on a base table:** ranking by `p × m` alone lost up to 0.12 of stake, and a shortlist of the top 18 up to 0.09
  with long shots about. Swap legs one at a time from several starts instead; it matched brute force (Sprint 15).
- **Sleeper Flex:** also the top N by `p × m`, and exact: legs are independent, so the average payout is a sum of products of
  `p × m`. Only a slip that passes the payout cap can be beaten by another; its EV still counts the cap.
- **Every platform:** at most one leg per game and one promo leg per slip, as today. That already satisfies "at least
  two teams".

**Edge** stays "probability minus break-even", so edges compare across platforms. The break-even is per leg:

| Model | A leg's break-even |
|---|---|
| Fixed table | the reference slip's, as today |
| Per-pick | `1 / (m × f^(1/n))`, with n the reference slip's size and f what that size pays over the product |
| On a base table | Standard: the reference slip's break-even `/ m`. Flex: solved beside legs that just break even, since a miss still pays |

Useful check values, all-hit: PrizePicks Power 57.74 / 55.03 / 56.23 / 54.93 / 54.66%; Underdog Standard before the
payout factor 53.45 / 53.58 / 53.73 / 54.93 / 55.29%. With the 0.95 factor
a 3-pick Standard needs 54.5%. A Sleeper pick at the usual 1.78
needs 56.2% with no extra for size; on slip B's 1.08 it needs 54.8%.

**Promos per platform.** A boost multiplies profit and a bonus entry pays profit only, as today, unless
`platforms.json` says otherwise. Where the rule is unknown, offer the promo with "rule not confirmed" beside it
instead of hiding it. Platform credit is counted at face value and labelled "paid as credit".

## 6. The page

```
Lineup EV Optimizer
[Run settings]  leagues · stake · platforms (chips)
[Phone alerts]
[Run]  Auto runs  Fresh odds
Overview   ── one row per platform, best EV first
  Sleeper      Max 3         +$0.88   fetched 2 min ago
  Underdog     Standard 3    +$0.11   estimated
  PrizePicks   couldn't be read: 403
▼ Sleeper     ── the open platform: its promo, its board, Best Slips, Top Legs, Unpriced
```

- **Overview:** each row has the platform, its best slip, that slip's EV, and a state in words. Rows with an EV first,
  best on top; then rows needing something. Order is fixed when a run ends and doesn't move while
  the next run is going.
- **Opening a row:** on desktop the detail sits below the overview; on a phone it replaces it, with Back. The open
  platform is in the URL (`#sleeper`), so reload and the back button work. The best row is open after a run unless the
  user chose another.
- **Setup:** platform chips join Run settings and are saved with them. The board strip and Promos move into the
  platform's detail, because both now belong to one platform. This changes Sprint 12's order, so get sign-off first.
- **Progress:** one bar as now, with the step naming the platform or sportsbook.

**Laws of UX applied** (lawsofux.com). Use these as review questions, not decoration:

| Law | Here |
|---|---|
| Hick's Law, Choice Overload | the overview offers one slip per platform; filters live one level down |
| Miller's Law, Chunking | a row per platform, in two groups: playable, needs something |
| Jakob's Law | list then detail, with a real back button |
| Von Restorff Effect | only the best row is emphasised |
| Law of Common Region | a platform's promo, board and report share one region |
| Doherty Threshold | opening a platform is instant: the data is already in the report |
| Fitts's Law | the whole row is the target, at least 44px tall |
| Tesler's Law | payout quirks stay in the engine; the page shows EV and a plain label |

**Look and motion:** keep achromatic-ledger (`.taste-skill/direction.json`). No platform brand colours or logos: names
in ink. *Estimated* is a neutral pill, not a warning colour. No entrance animation on the overview, and no motion when
rows re-sort; a new result may fade, as now. Respect reduced motion.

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

Good to run in parallel: an adapter and its page state once the report shape is fixed.
Keep the platform seam (Sprint 13) and the report change (Sprint 14) in the main session.

## 8. Sprints

Numbers continue `docs/sprints.md`. Renumbered on 2026-12-23, when the later platforms moved to §12. Each lists its
first failing tests; write the rest as you go.

### Sprint 13: the platform seam, and what's really out there
**Goal:** PrizePicks runs through the new seam with nothing visibly changed, and every guess in §3 has an answer.
**Done**, 2026-12-22 and 23: see `docs/sprints.md`. Underdog's payout rule matched a slip from the user's app; Sleeper's is still open.

### Sprint 14: Sleeper, and the overview
**Goal:** the first run that compares two platforms. The largest sprint: build it in the order below, committing each
part green.
0. Settle Sleeper's payout rule. **Done** 2026-12-23 (§3).
1. Per-pick payout model, side choice by `p × m`, slip building for it.
2. Sleeper adapter with the player-name cache; start times from the game picker.
3. The report's `platforms` level, board storage per platform, both migrations, the API.
4. The overview and detail, with platform chips in Run settings. `prototype` first; sign-off from screenshots.

**First tests:** a line at over 44% × 2.30 and under 56% × 1.63 plays the over (1.012 against 0.913), though the under
is likelier; the ladders in §3 pay what the app showed on Max, and on Flex within 1%
when all hit; best slip equals brute force on 9 games; a failed Sleeper board leaves PrizePicks'
entry untouched; an old `latest.json` opens; the row is reachable and opens by keyboard; at 390px the detail replaces
the overview and Back returns.
**Done when:** one run shows both platforms; either can fail alone; odds are requested once for both; a real
Sleeper slip that wasn't used to fit the rule matches the app within 1%.

### Sprint 15: Underdog
**Done**, 2026-12-23: see `docs/sprints.md`.
**Goal:** the first estimated platform, honestly labelled.
**First tests:** the user's NHL ladder (§3), all 22 figures; modifiers 0.91, 1.0 and 1.0 pay 5.91 / 2.95 / 1.09;
prediction-market lines are dropped; a one-miss Flex pays only the hits' modifiers; the payout factor scales EV and is
read from config; best Flex slips are within 0.01 of stake of brute force on 9 games; the overview says "estimated" in
text, not by colour alone.
**Done when:** ten props match the user's app for line and modifier (eight NHL and three NBA did on 2026-12-23), or the mismatch is
written in Notes and shown to the user.

### Sprint 16: a promo per platform
**Goal:** a Sleeper boost and an Underdog bonus entry priced in one run.
**First tests:** two platforms with different promos in one request; two promos on one platform are a 422; promos
aren't in saved settings; feed promos on Sleeper (`line_promotion`) become promo legs, over only for a free pick; an
unconfirmed rule is labelled.
**Done when:** the promo sits in each platform's detail and the overview marks rows that have one.

### Sprint 17: auto runs and alerts across platforms
**Goal:** the phone says which platform.
**First tests:** one failed platform leaves auto runs on; all failed switches them off and alerts at priority 4; the
same leg on three platforms appears once, on its best; three qualifying legs split over three platforms don't meet a
3-leg tier; an old `alerts_state.json` causes no false repeat.
**Done when:** a day of auto runs has passed with no platform rate-limiting the app.

### Sprint 18: polish and hardening
**Goal:** it feels like one tool. Review the page against §6 with `design-taste-frontend`, `review-animations` and
`break-ui`; run timing with all platforms (target: under 45 s fresh); README and DESIGN read end to end; delete dead
code. Then ask the user what to do with this file: delete it, or keep it under `docs/`.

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

## 10. Documentation updates

The terms, ADRs 0004 and 0005 and the backlog went in with Sprint 13; those files are now the source, not this one.
Still to come, with the sprint that ships it:

| File | Change | Sprint |
|---|---|---|
| `README.md` | title and intro: "pick'em platforms", with a table of them (board, payout, estimated or not) | 14 |
| `README.md` | "Using the app" for the overview; `--platform` and `--board` in the options | 14 |
| `README.md` | "Decisions and their trade-offs": *One side per line* becomes "the side worth more"; add guaranteed payouts only, and estimated platforms | 14 |
| `README.md` | "Limitations": platform feeds, and that California legality of these games is disputed | 14 |
| `README.md` | promos, auto runs and alerts | 16, 17 |
| `README.md` | References: add Playwright and the skills newly used | 18 |
| `DESIGN.md` | data sources; payout models and slip construction from §5; code layout | 14, then each platform |
| `web/index.html`, the page's `h1`, alert titles | Lineup EV Optimizer | 14 |

## 11. Risks

| Risk | Answer |
|---|---|
| A feed closes or starts blocking | that platform falls back to its saved board, then shows as failed |
| A payout table is wrong, so EV is wrong | `checked` dates, one real slip per platform as a test, and *estimated* labels |
| An EV looks too good | above +25% of stake without a promo, the page says "check the payout in the app" |
| A platform moves lines after the fetch | board age on every row; the user confirms in the app before entering |
| California restricts these games further | each platform can be switched off; nothing depends on any one of them |
| The overview hides a problem | failures are rows with reasons, never missing rows |

## 12. Later platforms

Not being built: no sprint, probe or code until the user asks. Kept so the research isn't lost; probe again first, as
feeds change. The page, engine and storage in §4 to §6 are shaped so each can be added as an adapter and an entry in
`platforms.json`. When one is picked up, number its sprint after the last in `docs/sprints.md`.

| Platform | California product | Board | Payout model |
|---|---|---|---|
| ParlayPlay | Rumble | public feed [probed] | per-pick, guaranteed |
| Dabble | All-In / Hedge | **blocked: 403 [probed]** | fixed table |
| Betr | Perfect / Dynamic | uploaded | fixed table; all-under slips pay less |
| Chalkboard | Showdowns | none | per-pick, guaranteed; typed in |
| Boom | Pick 'Em Royale | none | typed in |

### Dabble
- **Blocked** [probed]: the first request ever made, `/competitions/active/`, answered 403 with Cloudflare's "you have
  been blocked" page. Not retried (ADR 0005). Everything below is unconfirmed; without a board, Dabble is a slip
  check.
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

### ParlayPlay
- **Board** (GET, no login) [measured 2026-07; two other projects got 403 since]:
  `https://parlayplay.io/api/v1/crossgame/offering/`, one response of about 6 MB. Some code uses
  `/crossgame/search/?sport=…&league=…`. There is no `api.parlayplay.io`.
- **Headers:** `Accept: application/json`, `Referer: https://parlayplay.io/`, `X-Requested-With: XMLHttpRequest`,
  `X-Parlay-Request: 1`. Send no `User-Agent` of your own: it would clash with Scrapling's browser profile.
- **[probed]** Answered 200 with `players[]`, 2,407 of them, 12 MB, using the headers above. `matchPeriods` were `FG`,
  `H1` and `Q1`. `isMainLine` is per period, so filter on both. 2,224 of 3,441 NBA and NFL full-game main lines are
  two-sided; inverse prices sum to 1.11.
- **If it answers 403 or a challenge page,** stop, report it, and leave ParlayPlay on the slip check.
- **Shape:** `players[]` (older: `offerings[]`): `player.fullName`, `match.matchDate`, `match.homeTeam` / `awayTeam`
  (`teamAbbreviation`), `match.league.leagueNameShort`, `stats[]` with `challengeName` and `altLines.values[]`:
  `selectionPoints`, `decimalPriceOver`, `decimalPriceUnder` (0 = not offered), `isMainLine`, `matchPeriod`. Keep
  `FG` main lines only.
- **Stats** [probed]: NBA `Points, Rebounds, Assists, 3PT Made, Pts + Reb + Ast, Pts + Reb, Pts + Ast, Reb + Ast,
  Steals, Blocks`; NFL `Pass Yds, Pass TDs, Pass Attempts, Pass Completions, INTs Thrown, Rush Yds, Rush Attempts, Rec
  Yds, Receptions, Rush + Rec Yards`; NHL and MLB [probe].
- **Trap:** MLB `Strikeouts` means batters; pitchers are `SO (K)`.
- **Payout** [official]: a perfect Rumble entry is guaranteed stake × Target Score. That the Target Score is the product
  of the picks' multipliers is a guess [probe]. Until it's confirmed, mark ParlayPlay *estimated*. No Flex until a
  Rumble table is seen.

### Betr
- **No board without a login**, so the user saves it: at picks.betr.app, DevTools → Network → filter `graphql` → the
  `LeagueUpcomingEvents` request → Copy response → a `.json` file, one per league. Accept several files at once.
- **Refuse `.har` files and anything with request headers:** they'd contain the login token. Keep only the response
  body.
- **Shape:** `getUpcomingEventsV2` → event (`date`, `name`) → `teams[]` → `players[]` → `projections[]`: `type`, `key`,
  `value`, `nonRegularValue`, `allowedOptions[].outcome` (`MORE`/`LESS`), `marketStatus`, `isLive`.
- **Use `type: REGULAR` only.** In every other tier `value` is a placeholder and the payout isn't on the board.
- **Payout** [measured 2026-10, review sites differ: probe]: Perfect 2–6 = 3 / 6 / 10 / 20 / 35. **All-under slips pay
  less:** 2.75 / 5.5 / 9 / 18 / 31.5. Dynamic by misses: 2 = 2 / 0.5; 3 = 3 / 1; 4 = 6 / 1.5; 5 = 10 / 2 / 0.4; 6 = 20
  / 1.5 / 1. All-under Dynamic 5 = 9 / 1.75 / 0.25; sizes 2–4 and 6 [probe], and until known don't build all-under
  Dynamic slips of those sizes.
- **Stats:** NBA `POINTS, REBOUNDS, ASSISTS, POINTS_REBOUNDS_ASSISTS, POINTS_REBOUNDS, POINTS_ASSISTS, ASSISTS_REBOUNDS,
  THREE_POINTERS_MADE, STEALS, BLOCKS, STEALS_BLOCKS, TURNOVERS`. NFL, NHL, MLB keys [probe].

### Chalkboard and Boom
- **Chalkboard:** its board is tied to the phone app through Apple's device attestation. Don't attempt it. Straight
  slips multiply the pick prices [measured: 1.78 × 1.75 = 3.12]. A Shield (insured) 3-pick paid 2.26 / 1.2.
- **Boom:** app only, with a login. A guaranteed Royale payout isn't documented, so its slip check says so.

### Slip check
For platforms whose board can't be read, and any one-off offer.
- **Slip check:** a form for 2–8 picks: search a player (names from any fetched board), stat, line, side, optional pick
  multiplier; then the payout shown for a perfect entry, and optionally for one and two misses. It prices with the same
  engine and answers with EV, each pick's probability, and the lowest payout worth taking. It uses the stake and devig
  method from Run settings and is never saved.
- **API and states:** `POST /api/slip-check`; a report `status` of `no_board`; its rows come last in the overview.
- **Postel's Law:** the slip check accepts "O 24.5", "Over 24.5" and "24.5+", where "24.5+" reads as over 24.5.

### Sprint sketches
**ParlayPlay.** **Goal:** a fifth board, if the feed still answers. If it doesn't, do only the first test and fold it
into the slip check.
**First tests:** a challenge page is a failed board with a plain reason; quarter and half lines are ignored; MLB
`Strikeouts` maps to batters; a price of 0 means the side isn't offered.
**Done when:** ParlayPlay is in the overview, *estimated* until a real Target Score matches.

**Dabble.** Only if its feed stops refusing. **Goal:** a third platform, on a fixed table with a feed that must be
asked gently.
**First tests:** prices join on (marketId, selectionId) when selection ids repeat; a line at 1.60 / 2.30 is unpriced
as an "adjusted pick"; Hedge 5 pays 10 / 1.5 / 0.4; a 403 ends the fetch without a retry; no more than 15 games are
requested.
**Done when:** Dabble shows in the overview with All-In and Hedge named as in the app.

**Slip check.** **Goal:** Chalkboard, Boom and any one-off offer can be priced.
**First tests:** a typed 2-pick at 3.12 returns the EV worked by hand; the lowest payout worth taking is `1 / (p1 ×
p2)`; a pick no sportsbook prices names that pick; two picks from one game are refused with the reason; "O 24.5",
"Over 24.5" and "24.5+" read alike.
**Done when:** a real Chalkboard slip can be priced from a phone in under a minute.

**Betr by upload.** **Goal:** Betr's board from the user's own browser, with no token ever stored.
**First tests:** a HAR file, or JSON holding an `authorization` header, is refused and nothing is written; two
leagues' files merge; non-REGULAR tiers are ignored; an all-under slip uses the lower table; a board over 30 minutes
old warns, and auto runs skip it.
**Done when:** the how-to is on the page and the user has done it once unaided.
- **Betr:** also build the best slip with at least one over, and keep whichever has the higher EV after the all-under
  cut.
- All-under break-evens, 2 to 6 picks: 60.30 / 56.65 / 57.74 / 56.10 / 56.27%.
- Betr Bucks pay one step lower on the table (one source) [probe].
