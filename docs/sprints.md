# Sprints

Each sprint is a thin, shippable vertical slice, built test-first. Terms follow `GLOSSARY.md`; the
architecture is in `docs/adr/0001-web-app-single-container.md`.

## Backlog

| # | Goal | Done when |
|---|---|---|
| 0 | Tooling and walking skeleton | `make test` green; `docker compose up` serves the UI shell and `/api/health` |
| 1 | Drop a board, run with defaults, see a report | Board upload persists to the volume and shows its age; Run returns a Report rendered as Best Slips / Top Legs / Unpriced; e2e smoke passes |
| 2 | Run settings | League chips, stake, Advanced panel (hours, devig, ref slip, top N, no-cache); type/size filters on the Report without re-running; settings remembered (promotions excluded); JSON download |
| 3 | Promotions | None / Bonus / Boost × control; feed promos toggle; promo-leg picker built from the board |
| 4 | Progress and polish | ~~Streamed run steps~~ (done in Sprint 3); motion and interaction pass (Emil Kowalski skills); taste-skill review; dark mode; mobile reflow; config override mount; README leads with the app |
| 6 | Faster fetching, same politeness | Runs time themselves per book; a run fetches only what the board can use; books fetch in parallel, each paced on its own; a recorded live run beats the 208 s baseline |
| 7 | Concurrent requests per book | Pacing per book in `books.json`; a rate-limited book backs off and says so; a full slate runs fresh in under 30 s |
| 8 | Board from the partner feed | Every run fetches the board itself; a manual run falls back to the saved board when the fetch fails; the CLI fetches by default; no stealth browser |
| 9 | Auto runs | Settings live on the server; auto runs on the quarter hour survive restarts; a failed board fetch switches them off; the page shows the latest run's report |
| 10 | ntfy alerts | Topic setup (own or random, check, test); medium and high alert tiers with adjustable edge and leg count; repeats drop to priority 1; a failed board fetch alerts at priority 4 |
| 11 | UX/UI pass | Review against the laws of UX with taste-skill and Emil Kowalski's skills, keeping achromatic-ledger; major changes signed off from before/after screenshots |
| 13 | The platform seam, and probes | PrizePicks runs through the seam unchanged; every platform's feed and payout rule is confirmed or marked |
| 14 | Sleeper, and the overview | One run compares two platforms; either can fail alone |
| 15 | Underdog | Champions slips, labelled estimated |
| 16 | A promo per platform | Different promos on two platforms in one run |
| 17 | Auto runs and alerts across platforms | Alerts name the platform; one failure doesn't stop auto runs |
| 18 | Polish and hardening | UX review done; all platforms fresh in under 45 s |

Only PrizePicks, Sleeper and Underdog for now. Other platforms are in `docs/EXPANSION.md` §12, with no sprints yet.

## Sprint 0: Tooling and walking skeleton

**Goal:** every later sprint can start with a failing test and end with a running container.

**Done criteria**
- [x] `ppopt.web` FastAPI app: `/api/health`, SPA fallback, unknown `/api/*` → 404 (pytest)
- [x] Dockerfile (node build stage → python slim runtime, no stealth browser), compose file with data volume and optional `config/` mount, Makefile
- [x] Node LTS installed (v26 "Lithium" via nvm; image builds on `node:26-alpine`)
- [x] Emil Kowalski's skills installed user-wide (`npx skills add emilkowalski/skills -g` → `~/.agents/skills`, symlinked into `~/.claude/skills`)
- [x] `web/` scaffold: React + TS + Vite, Vitest + Testing Library, Playwright; one failing-then-passing component test
- [x] `docker compose up` serves the shell; e2e smoke hits it

**Review:** done 2026-11-02. All criteria met; `make test` green (190 pytest + 3 Vitest), e2e smoke green against the container.

**Notes**
- The e2e smoke caught a real bug: `ppopt` is pip-installed in the image, so the `__file__`-relative
  `web/dist` path pointed into site-packages. The static dir now comes from `PPOPT_WEB_DIST` (set in the
  Dockerfile), falling back to the repo path for local runs.
- `make` is not installed in WSL (`sudo apt install make`); the targets were run by hand.

## Sprint 1: Drop a board, run with defaults, see a report

**Goal:** the app does the CLI's default job end to end in a browser.

**Done criteria**
- [x] `PUT /api/board` saves the upload to the data volume (rejects anything that isn't a projections feed); `GET /api/board` returns its age and line count
- [x] `POST /api/run` runs the engine with CLI defaults and returns the Report; engine errors come back as 422 with the message, a stale board (>30 min) adds a warning
- [x] UI: drop or choose a board, see "saved N min ago" with a stale flag, Run, see Best Slips / Top Legs / Unpriced and any warnings
- [x] "How to get a board" steps with links to app.prizepicks.com and the projections feed; open when there is no board or it is stale
- [x] e2e: upload a board, reload (persisted), run, read the report

**Notes**
- `cli.report_for` is now the shared engine entry point for the CLI and the web app; legs carry a `matchup` label.
- The CLI's config root had the same pip-install problem as the SPA path: it's now `PPOPT_ROOT` (set to `/app`
  in the image), and the odds cache lives in the data volume.
- `make e2e` runs a separate compose project on port 8001 with `PPOPT_ODDS_FILE` pointing at
  `tests/fixtures/markets.json`, so it's deterministic and doesn't need live books or a US connection. The spec
  shifts the fixture board's start times to two hours from now.
- A board with no games left in the window now fails fast with "save a fresh board" instead of fetching both books first.

**Review:** done 2026-11-02. Checked against live books with a fresh board; added in-page board instructions.

## Sprint 2: Run settings

**Goal:** everything the CLI can tune (apart from promotions) is a control on the page.

**Done criteria**
- [x] `GET /api/options` serves leagues, devig methods, reference slips and defaults from the engine and `payouts.json`
- [x] `POST /api/run` takes `{sports, stake, hours, devig, ref_slip, no_cache}`; every field optional, unknown fields and bad values are 422
- [x] League chips and stake on the page; Advanced panel with hours ahead, devig, edge reference slip, legs to show, fresh odds
- [x] Run is blocked with a reason when no league is picked or stake/hours aren't positive
- [x] Report filters by slip type and size, and legs to show, change the view without re-running
- [x] Settings and filters remembered in the browser (`localStorage`), validated against the engine's options on load; fresh odds is per-run and never remembered, and promotions won't be either
- [x] Download JSON saves the report as `ppopt-report-<local time>.json`
- [x] e2e: change leagues, stake and reference slip, run, filter, download, reload and see settings kept

**Review:** _pending_

## Sprint 3: Promotions

**Goal:** every CLI promotion is available on the page, with promo legs picked from the board instead of typed.

**Done criteria**
- [x] `POST /api/run` takes `bonus`, `boost` (> 1), `promo_legs` and `feed_promos`; more than one kind of promotion is a 422, as on the CLI
- [x] Promo legs arrive structured (`sport, matchup, player, stat_label, side, line`) and go through the CLI's own `--promoLeg` parsing, so an unpriceable leg is a 422 carrying the engine's message
- [x] `GET /api/board/lines?sports=&hours=` lists the board's priceable standard lines in the window (deduped, sorted); the parsed board is cached per upload
- [x] Promotion control: None / Bonus entry / Boost × / Promo legs; Run blocked with a reason for a boost ≤ 1 or Promo legs with none added
- [x] Feed promos toggle; disabled with a note under Bonus or Boost, where the engine ignores them
- [x] Promo-leg picker: search the board's lines, choose one, pick Over/Under and a half-point promo line, add; remove from the list
- [x] Promotions are never remembered
- [x] e2e: a promo leg picked from the board shows up priced (`manual`) in Top Legs; Bonus entry runs Power slips only
- [x] Run progress (pulled forward from Sprint 4 at review): a progress bar with a percentage and the current step

**Progress notes**
- Progress is counted in sportsbook requests, which is where a run spends its time (1–2 s polite delay each);
  pricing the board's lines afterwards is instant.
- The engine estimates each book's requests per league from the board and `books.json` before fetching; each
  book replaces its estimate with the exact count once it has read that league. Tests pin that a collector's plan
  equals the requests it makes. A failed book's unfetched requests are dropped from the total.
- `POST /api/run` streams NDJSON (progress events, then `report` or `error`) when asked with
  `Accept: application/x-ndjson`; otherwise it still returns plain JSON. The bar never moves backwards.
- Live check, 2026-11-02: first estimate 46, actual 41, 66 s with fresh odds.

**Review:** done 2026-11-02, with run progress added.

## Sprint 4: Progress and polish

**Goal:** the app looks and behaves like a finished tool, and the README leads with it.

**Done criteria**
- [x] Streamed run steps: done in Sprint 3 (progress bar with percentage)
- [x] No-props warning: a book with games in the window but no player props posted says so, instead of a league
      silently priced by one book
- [x] Config override mount: an edited `payouts.json`, `books.json`, `stats.json`, `teams.json` or `aliases.json`
      in `config/` replaces the built-in one, for the app (mounted read-only) and the CLI, from the next run
- [x] Motion and interaction pass (`emil-design-eng`): press feedback on every pressable (scale 0.97, 160ms, strong
      ease-out), hover gated to fine pointers, the disclosure chevron rotates, results arriving fade in once
      (180ms, opacity only). Filters, chips and typing don't animate. Reduced motion drops the movement.
- [x] taste-skill review (app-screen run): style **achromatic-ledger** (seed 931360211); face: blue-grey ledger ground
      under white cards, Geist (self-hosted), an ink slip mark. Before: 2 FAIL (indigo accent, text 15px from the edge),
      2 WARN, uppercase table headers and badge, 7 type sizes. After: 0 FAIL, 0 WARN on lint and the inspector at
      1440/768/390; the slip EV is now the screen's largest figure; settings are a card with labelled leagues; an
      honest "No report yet" state replaces the empty screen.
- [x] Dark mode: System / Light / Dark switch in the header, remembered, applied before first paint
- [x] Mobile reflow: below 40rem the Top Legs table becomes one card per leg and the unpriced list wraps; e2e checks
      nothing scrolls sideways at 375px
- [x] README leads with the app: quick start with Docker, using the app, then the CLI

**Notes**
- The app-screen rules say a working screen performs no entrances, so the motion pass's first draft (a staggered
  slide-in of report sections) was cut back to a single fade when a result arrives. The two skills agree on
  everything else.
- The taste inspector runs against Playwright's Chromium: `CHROME_PATH=~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome`.
- Added at review: Best Slips legs never wrap mid-phrase. Desktop and tablet: one slip per row, each leg on one line in
  aligned columns (odds, sport, matchup, player, line). Phone: two lines per leg, the line beneath, nothing cut off.
  e2e checks all three widths.
- `CLAUDE.md` names the external skills and when to use each; the README's References section lists their repos and
  install steps.

**Review:** done 2026-11-02.

## Code review (web app changes since 9a16d2e)

Ten findings, all fixed test-first:
- A run going when the board was replaced could report the old board's results on the new one: the board is locked
  while a run is going.
- Promo legs outlived their league or board and failed the whole run: Run is blocked with a reason when a promo
  leg's league isn't selected, a new board clears promo legs, and engine messages say "promo leg", not `--promoLeg`.
- A run kept scraping after its browser went away: closing the stream cancels the run at its next request.
- Board upload blocked the event loop while parsing: it runs on a worker thread and primes the board cache.
- Bonus and boost runs sent `feed_promos: true` and got a spurious warning: only sent when they apply.
- The no-games error told live-fetch CLI users to save a board: it now fits both front doors.
- Games with only dropped feed promos were still fetched from FanDuel: they're left out.
- The board was parsed twice per run: `report_for` hands its parse to `run`.
- The board cache could hand out a stale payload between concurrent requests: it's swapped whole under a lock.
- "Legs to show" took 0.5 and showed an empty table: whole numbers of 1 or more only.

## Worst-case devig as the default

Every leg is priced under all four devig methods and keeps the lowest win probability for its side; the four
methods stay selectable. Terms are in `GLOSSARY.md` (*Devig method*, *Worst-case devig*).

**Done criteria**
- [x] `--devig worst` is the CLI default; `multiplicative`, `additive`, `power`, `shin` still selectable
- [x] Worst case is per leg: the leg is priced whole under each method (book average, promo main-line reprice), and
      the lowest win probability for the leg's side wins
- [x] Where methods disagree on the side, the leg plays the side whose worst case is higher; forced sides
      (over-only lines, promo legs) keep their side
- [x] `/api/options` lists `worst` first and defaults to it; `/api/run` accepts it
- [x] The devig dropdown opens on "Worst case (lowest of four)"; a devig saved before this change moves to worst
      case once, then the user's choice is remembered

**Notes**
- On a two-way market the methods always rank the same way: multiplicative gives the favourite its lowest
  probability, power gives the underdog its lowest, and Shin equals additive. So worst case usually matches
  multiplicative and only differs for legs played on their less likely side or where books disagree.

## Sprint 5: Run notifications

When a fresh run finishes, or any run fails, the app says so: in the page, and on the tab and the desktop when
you're looking elsewhere. Terms are in `GLOSSARY.md` (*Run*, *Odds cache*, *Run notification*). No new
dependencies: the pop-up and the alerts use the browser's own APIs.

**Done criteria**
- [x] The report carries `live_requests`, the number of sportsbook requests the run made live (not from the odds
      cache); canned odds (`PPOPT_ODDS_FILE`) count as live
- [x] A fresh run that finishes shows a pop-up: "Run finished" with the slip count and the best slip's EV; a failed
      run shows "Run failed" with the reason. A cached run shows nothing
- [x] The pop-up is a polite live region, has a close button, auto-dismisses after about 6s when seen, fades in
      (opacity only, none under reduced motion) and follows the ledger style
- [x] If the tab is hidden when the run ends, the pop-up waits for you to come back, the tab title gets a `✓` (or
      `✕`) prefix and the favicon a dot; both clear when the tab is visible again. No flashing
- [x] Settings → Advanced has "Notify me when runs finish" (remembered). Turning it on asks for notification permission; when
      granted, a hidden tab also gets a system notification (one at a time, clicking it focuses the tab and shows
      the report)
- [x] Where system notifications can't work (not a secure context, no `Notification`, mobile), the toggle is
      disabled with a reason; the pop-up and tab mark still work

**Notes**
- Research (GitHub/npm) found sonner, react-hot-toast and react-toastify maintained but unneeded for one pop-up
  kind, and push.js, react-web-notification and favico.js stale; everything is hand-rolled on the Notification and
  Page Visibility APIs (`web/src/notify.ts`, `useRunNotifier.ts`, `RunToast.tsx`, `tabMark.ts`, `systemNotify.ts`).
- System notifications need a secure context (`localhost` counts; a LAN IP over http doesn't) and fail in mobile
  browser tabs, so phones get the pop-up and tab mark only. The tab mark is static: Chrome throttles hidden-tab
  timers to once a minute after five minutes, so a flashing title would stall.
- The pop-up names slips as the report heads them ("Flex 5"), via a shared `slipName`.
- Found on the way: two board uploads at once could fail with a 500 (they shared one temp file, and the meta was
  read mid-write). The new e2e spec's parallel uploads exposed it; each upload now gets its own temp file and the
  meta is written and read under the board lock.

**Review:** done 2026-11-07.

## Sprint 6: Faster fetching, same politeness

A fresh run spent ~1.7 s per sportsbook request, ~1.5 s of it the deliberate pause, and the pause was shared by
both books (largest recorded run: 122 requests, 208 s). This sprint cuts requests the board can't use and lets the
books fetch side by side, each keeping today's rate. Terms are in `GLOSSARY.md` (*Run*, *Pacing*).

**Done criteria**
- [x] The report carries the run's timing: elapsed seconds overall, and live requests and seconds per book; the CLI
      footer and the web report show it
- [x] A run fetches only what the board can use: DraftKings subcategories for stats on the board in that league,
      FanDuel tabs for stats on the board in that game (lines and promo legs alike); the "no props posted yet"
      warning counts only those
- [x] FanDuel MLB `batter-props` and NHL `points-assists` tabs, which map to no stat, are gone from `books.json`
- [x] DraftKings and FanDuel fetch at the same time, each paced on its own (one request every 1–2 s per book);
      cancelling stops both; a failing book still leaves the other's markets
- [x] The progress step names every book still fetching (`DraftKings NHL · FanDuel NBA`); the percentage still
      counts requests across both
- [x] A recorded live run, with its timing, is noted below against the 208 s baseline

**Notes**
- Measured from the odds cache's file times before starting: ~1.7 s per request, ~1.5 s of it the pause, which
  both books shared because they ran one after the other.
- Live run, 2026-11-12 00:38 UTC, fresh (no cache), 7 NBA + 11 NHL games on a 31k-projection board: **89.8 s**,
  DraftKings 20 live requests in 34.9 s, FanDuel 58 in 88.8 s. The old code would have made ~99 requests on this
  board (DraftKings 20, FanDuel 79), ~170 s at 1.72 s each. A busy board needs every DraftKings stat, so the cut
  there is nil; FanDuel's comes mostly from the dead NHL tab across 11 games. FanDuel now sets the run time, at
  ~1.5 s a request, which is Sprint 7's target.
- FanDuel's config is now `"tabs": {tab: {market key: stat}}`, each market listed under the one tab it's fetched
  from (rush+rec yards appears on both NFL receiving and rushing; it's fetched from receiving). This also ends a
  double-parse of that market. The tab contents were read from cached responses, not guessed.
- Each book gets its own view of the run's `Http` (`for_book`), which records its live requests and time, and
  attributes its progress ticks; `Progress` no longer has one "current" book.
- Not test-driven, since thread races don't reproduce on demand: a lock around `Http`'s counters and `Progress`, and
  odds-cache writes made atomic (write aside, then rename).
- Refactor candidate for review: `estimate_requests` repeats the books' pruning rules to estimate up front.

**Review:** done 2026-11-12. `/code-review` (medium) found ten issues, all fixed test-first except where noted:
- "No props posted yet" no longer fires when a book has no market for any stat a game needs: FanDuel warns only
  if it fetched a tab and found nothing; DraftKings only if the league lacks the subcategories its stats come from.
- A board whose stats are all unmapped reports them as Unpriced again, without asking the books for anything.
- The timing line no longer calls a failed or idle book "from the odds cache": each book's timing records live,
  cached and failed, and reads "unavailable", "from the odds cache" or "made no requests" as it should.
- The report carries the timing line as `timing.summary`; the web shows that string, so the wording has one source.
- Timing lists books in book order, whichever finishes first.
- Progress events are sent under `Progress`'s lock, so two books ticking at once can't deliver them out of order.
- A book that breaks stops the other at its next request (`Http.stop`), and its error is the one raised, not the
  other book's `RunCancelled` (which the web stream would have swallowed, leaving the page waiting).
- Not test-driven: the odds-cache temp file is named by process and thread, and removed if the write fails.
- Refactor: `draftkings.needed_subcategories` and `fanduel.needed_tabs` serve both fetching and the up-front estimate.

## Sprint 7: Concurrent requests per book

**Done criteria**
- [x] Each book in `books.json` has `"pacing": {"in_flight": 3, "min_gap": 0.3}`, overridable through `config/`
- [x] A book never has more requests in flight than `in_flight`, nor starts two less than `min_gap` apart
- [x] On a 429 a book is rate-limited: it falls back to one request at a time, 1–2 s apart, retries that request
      once (honouring `Retry-After`), then fails with a warning that names the rate limit. (Changed at review: a
      403 is a refusal, not a rate limit; it gets the same slow-down and one retry, then fails as "refused".)
- [x] A full slate (NFL + NBA + NHL) runs fresh in under 30 s with no rate-limited warning

**Notes**
- Live run, 2026-11-12 01:22 UTC, fresh (no cache), 4 NBA + 13 NHL + 1 NFL game on the same 31k-projection board:
  **14.0 s**, DraftKings 32 live requests in 9.8 s, FanDuel 45 in 13.4 s, no rate-limited warning. Sprint 6's run
  made 78 requests in 89.8 s, nearly all of it the 1-2 s pause per request. (DraftKings went from 20 requests to 32
  because the window now took in an NFL game: its league page plus 12 subcategories.)
- The sources hand each league's requests to `Http` as one batch (`get_many`, answers in order), after the league
  page. `Http` paces each book with its own `Pacer`: at most `in_flight` requests at once, starts at least the gap
  apart. A book with no `pacing`, and any request made by no book (the CLI's PrizePicks fetch), keeps one request
  at a time 1-2 s apart.
- The fast pace measures its gap from one request's start to the next; the slow pace (unpaced books, PrizePicks, a
  book that pushed back) pauses 1-2 s after each request ends, as before.
- Rate-limited: a 429 (at first, a 403 too; see the review) to a book's request slows that book to one at a time, 1-2 s apart, and retries once after
  `Retry-After` (seconds or an HTTP date). Asking for more than 10 s fails the book at once; a second refusal fails
  it too. Either way the warning reads "<book> unavailable: rate-limited: ...". A book that recovered warns that it
  finished one request at a time. Requests made by no book (PrizePicks) are never retried.
- `fetch` now returns the response headers as a third value (for `Retry-After`); fakes returning two still work.
- Tests that passed when first written, guarding behaviour that arrived with the batch: a cancel stops the rest of a
  batch, and a request made by no book isn't retried.

**Review:** done 2026-11-12.
`/code-review` (medium) found ten issues, all fixed, test-first except where noted:
- A book that pushes back holds **all** its requests for the wait (`Retry-After`, or one 1-2 s pause), the retry
  included; before, only the refused request waited and the rest kept going. A request finishing can only push the
  next start later, so it can't cut a hold short (found while fixing this).
- The slow pace pauses after each request ends again (the start-to-start gap had let a slow request swallow its pause).
- Waits end early when the run stops or is cancelled (`Http`'s default sleep is its stop event; `Progress.cancel`
  stops the run's `Http`), and a request that waited checks the run is still going before it's sent.
- Only a 429 is rate-limited. A 403 retried and refused again reads "refused: HTTP 403 from … (blocked, or off a US
  connection)", and a recovered 403 adds no "lower its pacing" warning. A retry failing otherwise (a 500, say)
  reports its own status.
- Bad `pacing` (`in_flight` not a whole number of 1 or more, `min_gap` not 0 or more, either missing) makes that book
  unavailable with a warning saying so, instead of hanging (`in_flight: 0`) or crashing the run.
- Cleanups: one place makes a book's pacer, and a book keeps it for the run (a guard test, written after: a slowed
  book stays slowed when handed a view again); `raise_first_error` in `progress.py` serves both `collect_markets`
  and `get_many`; `Http.timing`'s docstring lists `rate_limited`.
- Live again after the fixes, 01:40 UTC: 14.2 s, DraftKings 32 in 10.0 s, FanDuel 45 in 13.5 s, no warnings.


## Odds cache: one minute

The odds cache now keeps a sportsbook response for one minute instead of five. With fresh runs at ~14 s (Sprint 7),
reusing odds up to five minutes old was no longer worth it: lines move faster than that. Runs within a minute of
each other still share answers. Terms are in `GLOSSARY.md` (*Odds cache*).

**Done criteria**
- [x] A cached response is reused for up to 60 s, then fetched again (`Http`'s default `ttl`)
- [x] `GLOSSARY.md`, `DESIGN.md` and the README say one minute

**Review:** done 2026-11-12.


## Sprint 8: Board from the partner feed

**Goal:** no more saving the board by hand. PrizePicks' partner feed
(`partner-api.prizepicks.com/projections`) serves the same board as the app's feed without DataDome; a probe on
2026-11-13 returned all 29,142 projections in one 1.6 MB page in 1.5 s, with or without browser headers, and the
engine's parser read it unchanged. Its only missing fields are `discount_name` and `discount_percentage` (feed promos
still parse, labelled "promo"). Decision: `docs/adr/0002-board-from-partner-feed.md`; terms in `GLOSSARY.md`
(*Board*, *Partner feed*).

**Done criteria**
- [x] The engine fetches the board from the partner feed over plain HTTP; a block, a non-JSON body or anything that
      isn't a projections feed is a fetch failure with a clear reason
- [x] The stealth browser is gone (`StealthyFetcher`, the `browser` flag)
- [x] CLI: `./getOdds` fetches the board by default; `--pp-file` still overrides; a failed fetch says how to save one
- [x] Web: every run fetches a fresh board first (a progress step) and saves it as the board; when the fetch fails the
      run uses the saved board with a warning saying why and how old it is, or fails asking for an upload when there
      is none
- [x] The page says where the board came from and when (fetched or uploaded); the upload is presented as the fallback;
      the page fetches a board on opening when there is none or it is stale, so the promo-leg picker has lines
- [x] e2e: a canned partner feed stands in for PrizePicks; specs cover a fetched run and the fallback to an upload
- [x] README, ADR 0001 and `DESIGN.md` no longer say the board must be saved by hand

**Notes**
- `prizepicks.fetch_raw` gets the board with `Http.get_bytes`: always live, never from or into the odds cache, and
  saved exactly as served. A dropped connection or timeout is a `FetchError` too; a cancelled run is not.
- `prizepicks.APP_URL` is the website's feed, for the manual fallback steps; `GET /api/options` serves it as
  `board_app_url`.
- `scrapling[fetchers]` stays: Scrapling's plain `Fetcher` won't import without it. The browser binaries
  (`scrapling install`, Playwright deps) are no longer needed.
- Web: every run's first progress step fetches and saves the board, then prices that copy. A failed fetch falls back
  to the saved board with one warning naming the reason, the board's source and age (it replaces the separate
  stale-board warning); with no saved board the run fails asking for an upload. `POST /api/board/fetch` fetches now
  (502 with the reason on failure); the page calls it on opening when there's no board or it's stale.
- Board meta records `source` (`fetched`/`uploaded`; older boards read as uploaded). One write lock covers every
  board write (upload, fetch, a run's fetch) for the whole fetch-and-save, so they never interleave.
- `PPOPT_BOARD_FILE` stands in for the partner feed, as `PPOPT_ODDS_FILE` does for the books. e2e mounts
  `web/e2e/.feed/` read-only and runs three Playwright projects in order: `feed-down` (the fallback specs, feed file
  removed), `feed-up` (writes the shifted fixture board as the feed), then every other spec in parallel.
- The board panel updates as soon as a run has saved its board, not when the report lands (asked for at review):
  the run stream sends a `board` event (the board info) straight after the board step when the fetch succeeded;
  a fallback run sends none; a run reusing a board fetched under a minute ago still sends it. `stream_run` hands the work an `announce` callback and ends only on `report`/`error`.
  Live: the event arrived 2.9 s into a 16.9 s run.
- Live, 2026-11-14 07:54 UTC, rebuilt app: `POST /api/board/fetch` saved 30,253 projections in 3.6 s; a fresh
  NBA/NHL/NFL run took 14.1 s (DraftKings 8 requests, FanDuel 46), 217 legs, no warnings.

**Review:** done 2026-11-14. Checked live in the app; the board's fetched time now updates mid-run.
Code review after the review (`/code-review`, prompted by "couldn't fetch the board" warnings): the container log
showed runs at 08:11:40 and 08:11:46 fetch the board, and one at 08:11:50 get **HTTP 429** from the partner feed,
fall back to a seconds-old board and warn as if broken. Ten findings, all fixed test-first:
- A board fetched under a minute ago (`REUSE_SECONDS`, the odds cache's minute) is reused by runs and
  `POST /api/board/fetch` without fetching; Fresh odds forces a fetch; an uploaded board never counts.
- One board `Http` per app, so board requests are paced one at a time, 1-2 s apart, across runs. A request made by
  no book now backs off like a book's (429 or 403: honour `Retry-After` up to 10 s, retry once); this supersedes the
  Sprint 7 note that requests made by no book are never retried. A 429 holds only that wait; later runs pace normally.
- A cancelled run checks before sending and before saving, and its pauses end early (`Progress.check`,
  `Http.stops_with`); an in-flight download can't be aborted.
- The board is saved as served (no parse-and-dump under the write lock); one feed-shape check
  (`prizepicks.read_feed`/`is_feed`) serves the CLI, the app's fetch and uploads.
- The server words a board's age as the page does (`just now`, `45 min ago`, `2 h ago`).
- Page: Run is held while the opening fetch is going ("Fetching the board…"); under StrictMode only one opening fetch
  is sent; a flaky Vitest age match (mine, from the board-event change) now pins its clock.


## Sprint 9: Auto runs

**Goal:** the app runs itself on the quarter hour while auto runs are on, whether or not the page is open, so
Sprint 10 can alert a phone. Decision: `docs/adr/0003-server-side-auto-runs.md`; terms in `GLOSSARY.md`
(*Auto run*, *Run settings*).

**Done criteria**
- [x] Run settings (leagues, stake, hours, devig, reference slip) live on the server (`GET`/`PUT /api/settings`); the
      page reads and saves them there, copying a browser's old saved settings across once. View preferences (legs to
      show, slip filters, browser notifications, theme) stay in the browser. Promotions and Fresh odds are never saved
- [x] One run at a time: a manual run while another run is going is refused with a reason
- [x] Auto runs on/off (`PUT /api/auto`), remembered across restarts; while on, a run starts at :00, :15, :30 and :45
      with the saved run settings (feed promos on, no promotions); a quarter mark that finds a run going is skipped
- [x] An auto run whose board fetch fails does not fall back: auto runs switch off and the page says why. Any other
      failure leaves them on
- [x] The server keeps the latest run's report (or failure) with how and when it started; the page shows it on
      opening, marked "Auto run · 14:15" or "Run · 14:08"
- [x] An open page sees an auto run as it happens: Run is held, its progress shows, its report replaces the old one,
      and it raises the usual run notification
- [x] e2e: switching auto runs on shows the next quarter mark; a started auto run is watched to its report; a failed
      board fetch switches auto runs off with the reason

**Notes**
- `ppopt.runs`: a `Runner` holds the one run slot (manual and auto alike; a second start is `Busy` → 409 "a run is
  already going (auto run)"). A run ending is recorded as latest (`latest.json`) before the slot clears and before
  anyone hears the end, so a page hearing a report can start the next run straight away. `Run` fans events out to
  the starter and any viewers; only the starter's stream cancels a manual run. This replaces `stream_run`.
- `GET /api/run/live` attaches to the run going: a snapshot (progress, and the board event if sent), then live
  events to the end; 204 when none. A cancelled or shut-down run ends viewers with "the run was stopped: …".
- `Scheduler`: acts on each quarter mark (epoch seconds % 900) at most once, only within 60 s of it, and never on
  marks passed before the app started. It sleeps at most 60 s at a time and stops with the app.
- Auto runs: saved run settings, feed promos on; the board fetch has no fallback (`board_for_run(fallback=False)`):
  a failure switches auto runs off with `off_reason`. `on_auto_run_end` is the seam Sprint 10's ntfy alerts use.
- A plain (non-NDJSON) `POST /api/run` that fails is a 422 even for an engine crash, as the stream already said.
- Page: run settings load from and save to the server (debounced, valid values only, sent on `pagehide` if
  pending); a browser's old saved run settings are copied across once. Status is polled every 5 s while visible and
  30 s while hidden (so a background tab still notifies about auto runs); a run the page didn't start is watched to
  its end, and a run that started and finished between polls is caught up from `latest`. A 409 attaches instead
  of failing.
- e2e: `PPOPT_E2E=1` enables `POST /api/auto/run-now`. Specs run one at a time (`workers: 1`) since only one run
  goes at once; `e2e/test.ts` switches auto runs off and restores run settings after each test; `holdFeed()`
  (`e2e/board.ts`) swaps the feed file for a named pipe so a spec can hold a run mid-fetch. This supersedes the
  Sprint 8 note that other specs run in parallel.
- Found at the end: the 409 detail named the other run's start time in the container's zone (UTC); it now names
  only the kind of run, and the page shows the time from `/api/status`. Fresh odds' hint still said "5-minute cache".

**Review:** done 2026-11-14. A real auto run fired at 09:30:00 UTC with no page open: 317 legs in 17 s, no
warnings, next run 09:45.
`/code-review` found ten issues, all fixed test-first:
- Runs have ids (`uuid4().hex`): in `/api/status` (`running.id`, `latest.id`), `/api/report/latest` and
  `latest.json` (null for runs recorded before ids), and both streams open with
  `{"type":"run",id,started_by,started_at}`. The page knows runs by id instead of six ordering refs; its own run's
  mark uses the server's `started_at`, and a POST that never started a run can't claim the next recorded one.
- A dropped stream is not a failed run: the next status poll decides (watched again, shown from latest, or "the run
  was stopped", with no notification). A stopped run never notifies.
- A 409 no longer holds Run once no run is going.
- Settings: `PATCH /api/settings` merges a subset under a lock; responses carry `updated_at` and `/api/status`
  `settings_updated_at`. The page sends only changed fields, reloads when another tab saved, keeps its own unsaved
  edits, and sends a pending change on `pagehide` at once.
- The latest run is kept in memory before it's saved, so a failed write can't hide it.
- One atomic-write helper (`runs.write_aside`) serves the board and the JSON files; one `message` helper on the page.
- e2e: Playwright defaults to :8001 and `e2e/test.ts` refuses :8000 (its reset would switch the real app's auto
  runs off); `holdFeed` releases a board of any size (`e2e/hold-feed.spec.ts`, ~400 KB through a slow reader).


## Sprint 10: ntfy alerts

**Goal:** every auto run ends in a push to the user's phone through [ntfy](https://ntfy.sh), loud only when it
matters. Terms in `GLOSSARY.md` (*Alert*, *Alert tier*, *Qualifying leg*).

**Done criteria**
- [x] Alert settings on the server: ntfy server (default `https://ntfy.sh`), topic, optional access token (never
      sent back to the page), and the two tiers: medium (on, edge ≥ +0.5 pts, 3+ qualifying legs, priority 3) and
      high (on, edge ≥ +1.0 pts, 3+ qualifying legs, priority 4); each tier switchable, edge 0.1–20 step 0.1, legs 1–6
- [x] Every auto run sends one alert: the high tier if met, else medium if met, else priority 1. A tier sends at its
      priority only when its qualifying legs changed since its last alert; a repeat goes at priority 1
- [x] The alert's title names the tier, how many legs qualify and the bar, and the time (`HIGH · 4 legs ≥ +1.0% ·
      14:15`, or `14:15 · best +0.3%`); its body lists the six best legs by edge, one per game, best first, feed
      promo legs marked
- [x] A failed board fetch alerts at priority 4 (and auto runs switch off, as in Sprint 9); any other failure
      alerts at priority 1 with the reason
- [x] An alert that ntfy refuses or can't be reached is shown on the page ("alert not delivered: …"); auto runs go on
- [x] Page: topic set by hand or *Random*; *Check* reports whether the topic looks unused, has recent messages, or is
      reserved (advice only); *Send test*; *Advanced* holds the server and token; a note that anyone who knows a
      public topic's name can read and post to it
- [x] Page: both tiers' switches, edge and leg count; a warning when medium's bar is above high's
- [x] e2e: a stand-in ntfy server records alerts; an auto run's alert carries the right priority, title and legs

**Notes**
- `ppopt.alerts` composes an alert from an auto run's outcome as pure functions; `/api/alerts` (GET/PATCH, token
  write-only), `/api/alerts/test`, `/api/alerts/check`. Settings in `alerts.json`, tier memory in
  `alerts_state.json`. `/api/status` carries `alerts_updated_at` and `latest.alert` (`{sent, priority, title,
  error}`, null for manual runs or no topic).
- Tier memory is saved only when an alert is delivered (an undelivered high alert goes again at 4), and a failed run
  leaves it alone. Titles use the chosen time zone (`tzdata` is a dependency) and are
  sent as RFC 2047 encoded words where not ASCII, which ntfy decodes (`server/util.go`). A reserved topic answers 403
  (`server/server_middleware.go`), so *Check* reads 403 as reserved.
- Seam: `create_app(ntfy_http=...)` at the HTTP level. e2e: `web/e2e/fake-ntfy.py` runs as the `ntfy` service
  (:8002 from the host, `http://ntfy` from the app), records publishes, answers polls, and 403s `reserved-topic`;
  `POST /api/alerts/forget` (e2e only) clears tier memory, and the per-test reset restores alert settings too.
- Page: *Phone alerts* card after Run settings, open while there's no topic; *Random* (`pp-` + 12 crypto-random
  characters), *Check*, *Send test* (saves a pending change first); *Server and token* (named so it doesn't clash
  with *Advanced*), the token saved by a button and never shown. One hook, `useServerSaved`, now backs both
  settings forms (debounced PATCH of changed fields, other-tab sync, pagehide keepalive).
- Live, 2026-11-14: `/api/alerts/check` on a fresh random topic against ntfy.sh answered "unused".
- Review fixes (2026-11-14):
  - A tier counts as changed only when a qualifying leg appears that wasn't in its last delivered alert; legs
    dropping out (their games started) go at priority 1. Tier memory names the server and topic it went to, so
    the first alert anywhere new is loud.
  - The alert is sent before the auto run counts as finished, so `latest.alert` is there when the run ends; an
    alert the app fails to compose is kept as not delivered (`priority`/`title` may be null).
  - The time zone is unset (titles in UTC) until chosen: the page saves the browser's on first load only, and
    *Server and token* has a *Time zone* field.
  - The folded summary shows the saved topic and server; *Check* and *Send test* save first, are disabled while
    the server is invalid, and their result is tied to server and topic. The latest run's alert note shows on load.
  - `runs.read_saved` loads both settings files; `models.changes_some` is the shared PATCH check; `/api/status`
    keeps both `updated_at`s in memory.

## Sprint 11: UX/UI pass

**Goal:** the page answers "which picks are worth playing right now?" on its first screen, and looks designed rather
than templated, keeping achromatic-ledger. Three audits (laws of UX and WCAG 2.2 AA; taste-skill app-screen review;
Emil Kowalski's motion, `break-ui` and `mobile-native`) found 45 issues; four were major and went to the user as
before/after mock-ups.

**Done criteria**
- [x] Major changes signed off from before/after screenshots: one-column order with Run and the report above the
      setup cards (M1, option B over a two-column rail); a phone Run bar held to the foot of the screen and the
      theme control at the page foot (M2); control edges at 3:1 (M3). Folding losing slips (M4) was declined.
- [x] At 1440x900 with a report, Run and the top of Best Slips are on the first screen; at 390x844 Run is in reach
      at any scroll position, with no sideways scroll
- [x] Worst-case data doesn't break the layout: long URLs in warnings and errors, long names, huge EVs, zero legs
- [x] An old report reads as old: dimmed with "Previous run · HH:MM" while a run goes or after a newer failure, and
      its age shown; a new result fades in, the report shown on opening doesn't
- [x] Pending, disabled and failed states are designed (busy Run reads "Running… 39%"; disabled buttons legible
      with a reason; an error card with Try again)
- [x] `lint.mjs --app web/src` and `inspect.mjs --app` at 1440/768/390: 0 FAIL, 0 WARN

**Notes**
- Layout: header, board strip, the Run row (Run, Fresh odds moved out of Advanced, why Run is held, Next run, Auto
  runs), progress or error, the report, then Run settings, Promotion and Phone alerts. Below 40rem Run and the Auto
  runs switch sit in a sticky bar; Next run stays in the page. Pressing Run scrolls its own progress card into view.
- Tokens: `--control` is #868b93 light (3.43:1 on white) and #60656d dark (3.06:1 on the dark surface).
- Report: Edge leads Top Legs, with a divider row at the reference slip's break-even and grey (not red) negative
  edges; one right-aligned column per book; money through `Intl` with thousands separators and no "−$0.00"; a
  three-line leg card on phones and a sub-line for sport and matchup on tablets; "worst-case devig" in the run line.
- Progress waits indeterminately ("Waiting for PrizePicks · 0:07") until requests are planned, moves linearly, and
  holds at 99% until the report arrives.
- Panels: league chips on are outlined in ink with a check; Run settings says when it was saved and that auto runs
  use it; a blocked Run explains itself at the field too; the promo picker is a plain list of buttons, its line
  checked on blur or Add; the board card offers a quiet "Upload a board instead" unless the board is missing, stale
  or failing; "Engine offline: retrying" after two unanswered status polls (the one-off `/api/health` check is
  gone).
- Phone alerts: starts folded (open state remembered per browser; folded on every load since Sprint 12's review)
  with *Set up* while there's no topic; compact tier rows under one Edge / Qualifying legs header; edge in % everywhere; *Alert times in* after the tiers, listing zones
  as "Los Angeles (GMT-8)" with the browser's first; Save token no longer overflows at 768.
- Motion and touch: no transitions during a theme switch; the toast pauses under the pointer or focus and fades out
  in 150 ms; reduced motion drops transforms but keeps colour and opacity; no tap flash, 16px fields on touch
  screens, taller tap areas; `theme-color` follows the theme.
- Keyboard order in the desktop Run row is Run, Auto runs, then Fresh odds (the switch sits at the far right); the
  order still reads sensibly, so it was left.
- Not run on a real phone: tap flash, iOS zoom and the status-bar colour were checked in Chromium's emulation.

**Review:** `/code-review` found nine issues, all fixed test-first except the two that change no behaviour (the edge
unit comments, and BoardPanel's copy of `useNow`, now the shared hook):
- "No report yet" also shows once a status look goes unanswered or a run followed here ends: it was blank when the
  engine was down at opening, or when Run was pressed before the first status answer and that run failed.
- Top Legs counts and divides by the edge as printed: a "0.0%" is break-even and clears; a leg with no edge reads
  "—", sits below the divider and isn't counted.
- Run settings' "Saved" names the day when it isn't today ("Saved Wed 09:12", "Saved 3 Nov 09:12" after a week).
- An error thrown while handling a status answer reaches the console, and isn't taken for the engine going away.
- The progress card's waiting clock counts from the server's start for the page's own run too, but never from later
  than the card appeared, so a server clock ahead of the page's can't hold it at 0:00.
- The time-zone list (some 400 labels) is built only while Phone alerts is open, with one formatter per zone and one
  cached label per zone.
- The page's two grounds live in index.css and index.html's `theme-color` metas only: the inline theme script and
  `theme.ts` read them from the metas (kept in `data-ground` once painted over); an e2e spec holds the metas to the
  computed `--ground`.

## Sprint 12: setup above the report

**Goal:** the page reads in the order it's used: set up, then Run, then the report. Sprint 11's M1 put the setup
cards below the report, which the user didn't intend; this sprint moves them back above Run and renames the
*Promotion* card and picker to **Promos** (GLOSSARY.md). Layout and naming only: no other visual change, nothing
folded or compacted.

**Done criteria**
- [x] One column, the same on desktop and phone: header, board strip, Run settings, Promos, Phone alerts, the Run row
      (Run, Auto runs, Fresh odds, why Run is held, Next run) and its auto note, progress or errors, then "No report
      yet" or the report, then the theme at the foot
- [x] At 1440x900 with a report and scrollY 0, Run and the Best Slips heading are on the first screen (Run at y≈574,
      Best Slips at y≈704 with the fixture board); Fresh odds stays level with Run
- [x] Below 40rem Run and the Auto runs switch keep their sticky bar at the foot of the screen, and pressing Run still
      scrolls the page's own progress card into view
- [x] The user-facing word is "Promos": the card title and its placeholder, the picker's group name, and the held-Run
      text "Add a promo leg, or set Promos to None."; code identifiers (`Promotion`, `NO_PROMOTION`) and the CLI keep
      "promotion"
- [x] `make test` (648 pytest, 283 Vitest) and `make e2e` (61) green; `lint.mjs --app web/src` 0 FAIL, 0 WARN;
      `inspect.mjs --app` on the e2e stack 0 FAIL, 1 WARN (see Notes)
- [x] Before/after screenshots at 1440x900 and 390x844 (first screen and full page) for the user's review

**Notes**
- Only App.tsx's order changed. No CSS rule depended on the old order: the phone Run bar is placed last in the column
  by `order: 1` on a sticky grid item, not by where the Run row sits, so it still rests under the theme at the very
  end. Two CSS comments that said the Run row sits "under the board" now say "above the report".
- On a phone the Run row's notes (Fresh odds, Next run) now sit just under Phone alerts, and the progress card starts
  below the first screen, so pressing Run scrolls to it, as Sprint 11 already did from deep in the report.
- `controls.spec.ts`'s "nothing below the settings moves when they land" now guards Run itself, which sits under the
  setup cards and their placeholders.
- `inspect.mjs` on the e2e stack warns `tiny-text` (50% of the text under 13px). It counts characters over the whole
  page, so order doesn't move it: HEAD before this sprint, built the same way with the same report, warns the same
  50%. The fixture report has five Top Legs rows, so the 11–12px labels outweigh the 14px data; Sprint 11's 0 WARN
  was on a full live board.

**Review:** `/code-review` found five issues; four fixed test-first, one kept:
- Phone alerts starts folded on every load: the open state is no longer remembered (`ppopt.alertsOpen` is no longer
  read or written; a stale key is left alone, as nothing reads it). Opening and closing it, and *Set up*, work as
  before.
- Nothing under Phone alerts moves when the alert settings arrive late with it folded (`controls.spec.ts`, at 1440,
  700 and 390 wide, with and without a topic). At 390 the no-topic line wrapped under the title as it landed and
  pushed the Run row's notes down 20px. Now the folded line is held open (a blank line) until the settings arrive,
  and below 40rem it always takes a line of its own under the title, so a phone's folded card is one line taller
  with a topic set than before; desktop is unchanged.
- The user-facing word is "Promos" in two more places: README's "Promos are supported too", and the API's refusal
  of two at once, "use only one promo per run: bonus entry, boost or promo legs". The CLI keeps "promotion".
- The Promos picker's group is named "Promo kind", so it no longer shares the name of its card.
- Kept: the reason Run is held still shows both at its field and beside Run. On a phone the cause and Run are seldom
  on one screen, and Run settings is two cards up from Run.
- `make test` (649 pytest, 282 Vitest) and `make e2e` (64) green; `lint.mjs --app web/src` 0 FAIL, 0 WARN;
  `inspect.mjs --app` on the e2e stack 0 FAIL, 1 WARN (the same `tiny-text` as above).

## Sprint 13: the platform seam, and what's really out there

**Goal:** PrizePicks runs through the new platform seam with nothing visibly changed, and every guess in `docs/EXPANSION.md`
§3 has an answer.

**Done criteria**
- [x] `docs/EXPANSION.md` §10's terms, ADRs 0004 and 0005 and the backlog are in the docs, committed alone
- [x] `tools/probe.py` reads each public feed politely, saves raw answers to `samples/probe/`, and stops at a refusal
- [x] `platforms.json` (overridable from `config/`), `sources/platforms.py`, `PlatformLine` and `Leg.platform`;
      PrizePicks' report equals the one recorded before the change, for a cash, boosted and bonus run
- [x] An unknown payout model is refused by name; a `config/platforms.json` override is used
- [x] `docs/EXPANSION.md` §3 updated; fixtures trimmed for the platforms that answered
- [x] Underdog's payout rule matches the user's app (2026-12-23): every size and tier of an NHL ladder, 22 figures,
      and an NBA one, 14 figures, from the feed's own modifiers
- [x] Sleeper's payout rule: settled (2026-12-23), and it passed a test ladder it wasn't fitted to
- [ ] Sleeper's feed matches the app: yes for NBA and NHL, **no for NFL** (0 of 16 props), cause unknown

**Probe results** (2026-12-22, 23:05 Pacific, one request at a time per platform)

| Platform | Board readable? | Payout rule confirmed? |
|---|---|---|
| PrizePicks | Not probed: already in use | No date recorded (`checked` is null) |
| Sleeper | Yes, with start times from the game picker | **No**: one slip paid the plain product, two paid 8% and 12% more |
| Dabble | **No: Cloudflare 403 on the first request** | Later |
| Underdog | Yes, the whole board, and three props matched the app | **Yes** for the table and modifiers; what a pool really pays is still a guess |
| ParlayPlay | Yes, no challenge | Later |
| Betr | Not probed: needs a login (uploaded) | Later |
| Chalkboard, Boom | Not probed: phone apps only (slip check) | Later |

**Notes**
- No NHL or MLB stat names were found: Sleeper, Underdog and ParlayPlay had no NHL props posted, and MLB is out of
  season. Rerun the probe on an NHL evening. (Underdog's NHL names were read on 2026-12-23: `docs/EXPANSION.md` §3.)
- `platforms.json` accepts only `fixed_table` for now; the other two payout models arrive with the code that prices them.
- `checked` is null for PrizePicks: `payouts.json` hasn't changed since the first commit and no check was recorded.

**Review:** `/code-review` in a fresh subagent found no change in PrizePicks' behaviour, and seven smaller things, all
fixed (the code ones test-first):
- An unusable `config/platforms.json` always says what's wrong: not JSON, not an object, or a payout file that isn't
  there used to escape as a bare exception. `/api/options` answers with that message instead of a plain 500.
- `docs/EXPANSION.md` §3 gained ParlayPlay's stat names, and three details an adapter could trip on.
- `tests/test_probe.py` holds the probe to one request, never retried, when a platform refuses.
- `make test` (669 pytest, 282 Vitest) and `make e2e` (64) green, with no change under `web/`.

**Retro:** the feeds disagreed with the public write-ups in both directions (Sleeper has start times; Dabble is shut),
so probe before planning a platform in detail.

**Scope change (2026-12-23):** the user narrowed the plan to Sleeper and Underdog beside PrizePicks. Dabble, ParlayPlay, the
slip check and Betr moved to `docs/EXPANSION.md` §12; Underdog is now Sprint 15, and promos, auto runs and alerts, and polish are
16 to 18. `tools/probe.py` asks only Sleeper and Underdog unless another is named.

**Correction (2026-12-23):** an earlier version of this entry called Sleeper's rule confirmed, from one slip. Two more
slips paid 8% and 12% over the product of their multipliers. One matching slip isn't a rule: fit on several, then check on
one that wasn't used.

## Sprint 14: Sleeper, and the overview

**Goal:** the first run that compares two platforms. Sleeper covers **NBA and NHL only**: its NFL feed doesn't match the app
(Sprint 13), so NFL lines from it are left out and the run says so. PrizePicks still covers NFL.

**Done criteria**
- [x] The per-pick payout model pays what the app showed on every ladder in `docs/EXPANSION.md` §3: Max to the cent or so, Flex within
      1% when all hit, capped at 1000x and 600x
- [x] A line is played on the side with the higher `p × m`; the best slip equals brute force on 9 games
- [x] Sleeper's board is read from its public feed, with player names kept for a day and start times from the game picker
- [x] One run shows both platforms, asks for odds once for both, and either can fail alone
- [x] `board.json` moves to `boards/prizepicks.json`, and an old `latest.json` still opens
- [x] `./getOdds --platform sleeper` and `--board PLATFORM=PATH` work; PrizePicks alone stays the CLI's default
- [x] The overview, with a platform's detail below it (desktop) or in its place (phone), signed off from screenshots
- [x] README, DESIGN and the page's title updated; review done, fixes in a second commit

**Notes**
- The review found nine bugs, each fixed behind a failing test. Most let one platform spoil another: a feed that changed
  shape, or a promo leg no book prices, now fails its own platform only. A bad answer for player names is never kept.
- `/api/options` lists each platform's reference slips. The page offers what the chosen platforms have; a saved slip none
  of them offers gives way to the lowest break-even, while the CLI refuses it (and a `--size` or `--payouts` that can't
  apply).
- The overview says how old a board is when the run didn't fetch it. The page fetches the PrizePicks board on opening only
  when PrizePicks is chosen.
- A slip that could pass its payout cap says so in the platform's warnings. Lines with no start time stay unpriced:
  matching them by teams and date isn't built, as every game seen was in the picker.
- Live check, 2026-12-23, both platforms, next 48 hours: PrizePicks 1,018 legs, best Flex 5 at -1.7%; Sleeper 1,296 legs,
  best Flex 5 at -2.2%.

## Sprint 15: Underdog

**Goal:** the first estimated platform, honestly labelled. Underdog guarantees no payout, so EV counts an adjustable share
of what its app shows.

**Done criteria**
- [x] The base-table payout model shows what the app showed on every ladder of different games in `docs/EXPANSION.md` §3: 39
      figures, to the last digit the app prints
- [x] A Flex that misses pays only its hits' modifiers; the payout factor scales EV, is read from
      `underdog_payouts.json`, and a bad one is refused by name
- [x] Best Flex slips equal brute force on 9 games, long shots included
- [x] Underdog's board is read from its public feed; prediction markets, live lines and empty ones are dropped, and
      promo lines are listed unpriced
- [x] The overview and the detail say "Estimated" in words, on a desktop and a phone, and the CLI does too
- [x] Ten props match the user's app for line and modifier (eight NHL and three NBA, 2026-12-23)
- [x] Review done, fixes in a second commit

**Notes**
- The review found no wrong slip EV, but eight other problems, each fixed. A mistyped `underdog_payouts.json` took down the
  whole page: a payouts file that can't be used now fails its own platform only. The Flex search, a shortlist at first, missed up
  to 0.09 of stake with long shots about: it now swaps legs until nothing improves. Edges against a Flex were up to 2 points
  off for modifiers far from 1, as a missed pick still pays.
- One league's failed request no longer costs the whole board; the platform's warnings name it. A refusal, or being told
  twice to slow down, still ends the fetch.
- An alert about a platform other than PrizePicks names it, and says "estimated". Choosing between platforms is Sprint 17.
- Live check, 2026-12-23, next 48 hours, Underdog alone: 562 legs (338 NBA, 224 NFL), best Flex 4 at +5.6% and Standard 3 at
  +5.0%. Both lean on the payout factor: they break even at 0.90, so if Underdog pays 10% under what it shows they lose.
- NFL lines were never compared with the app itself, unlike NBA and NHL. Against the sportsbooks they fit: 224 lines had an
  exact match and 23 had only a different line, where Sleeper's NFL feed was visibly wrong.
- MLB's stat names come from other people's code: the league is out of season, so none has been seen in the feed.
- No NHL game fell within 48 hours (the league's Christmas break), so NHL was read but not priced live.
- `platforms.json` in the plan held the payout factor; it sits beside the table it scales instead, so one file holds all
  there is to edit about Underdog's payouts.

## Sprint 16: a promo per platform

**Goal:** a Sleeper boost and an Underdog bonus entry priced in one run.

**Done criteria**
- [x] Each platform takes its own promo in one request; two on one platform are a 422; promos are never saved
- [x] A boost and a bonus entry are priced where picks have multipliers, equal to going through every outcome, cap and payout
      factor included; the best slip under either equals brute force on 7 games
- [x] Sleeper's feed promos (free picks, boosted picks) become promo legs, on the over only
- [x] A promo leg entered by hand carries its multiplier, on the page and with `@1.78` on the CLI
- [x] A rule that isn't confirmed says so, with what was assumed, on the page and in the CLI; Sleeper's credit is named
- [x] The promo sits in each platform's detail and the overview marks rows that have one
- [x] Review done, fixes in a second commit

**Notes**
- Sleeper's rules come from its terms, which say "profit" but give no formula. Underdog's aren't known: its help pages refuse
  automated reads. A screenshot of a slip with a boost or a bonus entry on either would settle it.
- Ranking legs by `p × m` isn't enough under a boost or bonus, as those count profit: the leg-swapping search from Sprint 15
  now does these too.
- The review found every slip's EV right, but a Sleeper promo leg's edge ignored the size bonus its slip loses: a boosted
  pick shown at +3.0% made a losing slip, ranked first and could set off an alert. Its break-even now bears that. Also fixed:
  several promo legs counting together towards an alert, though a slip holds one; kinds of promo a config leaves out; feed
  promos on whole numbers; one malformed promo failing the platform; and best slips past the payout cap, now searched for, though
  not always to the very best (within 5% of the stake on made-up boards of long shots; no real slip comes near the cap).
- An offer's own limits aren't checked. The user's Sleeper boost asked for three picks, one sport, 4.0x at least and $30 at
  most: the slip list by size, the leagues and the stake cover all but the least payout.
- Underdog's promo lines stay unpriced: none of 6,161 lines on 2026-12-23 was one.
- The page said a 1.4 boost turns 6x into 8.4x. The engine always priced 8x, by the profit; the text was wrong.

## Sprint 17: auto runs and alerts across platforms

**Goal:** the phone says which platform.

**Done criteria**
- [x] One failed platform leaves auto runs on; all failing switches them off, with one alert at priority 4 naming each
- [x] A leg several platforms offer is listed once, on the platform where its edge is best, by name; Underdog is always called
      estimated
- [x] A tier counts qualifying legs one platform at a time, and the title names the platforms with something new
- [x] What was last alerted is remembered per platform, and a memory from before then never makes a repeat
- [x] README and GLOSSARY updated
- [x] A day of auto runs has passed with no platform rate-limiting the app
- [x] Review done, fixes in a second commit

**Notes**
- `alerts_state.json` now holds `{tier: {platform: legs}}`. The old form didn't say which platform, so it counts as nothing: the
  first alert after the update may be loud about legs already alerted.
- A platform that fails, or is missing a league, keeps what it was last alerted for, so a flaky feed coming back with the same legs isn't news.
- When one platform's change at high takes the title, another's at medium is named in the last line ("Also medium: 3 legs on
  PrizePicks ≥ +0.5%"), as it's remembered from then on.
- The review found the missing-league case above: each league that failed for one run made the same legs loud again.
- Known, from Sprint 16: a tier can count one leg too few when a platform has several promo legs, as only its best promo leg is
  considered, even in a game a usual leg already covers. Left as it is: it can only make an alert quieter.
- The legs listed can be on a platform other than the title's, where they're better still. That follows from listing each once,
  on its best (decision 10 in `docs/EXPANSION.md`).
- The day of auto runs: 2026-12-23 21:00 to 12-24 20:45 (Pacific), 96 runs, none skipped or failed. All three platforms answered
  every time, and neither they nor the sportsbooks pushed back once (a retry that works is now logged too). Runs took 23 s
  (median), 29 s at most. All 96 alerts were sent: 84 silent, 6 medium, 6 high.

## Sprint 18: polish and hardening

**Goal:** it feels like one tool.

**Done criteria**
- [x] The page reviewed against `docs/EXPANSION.md` §6, its motion against `review-animations`, and its layout with worst-case data
- [x] All three platforms run fresh in under 45 s
- [x] README and DESIGN read end to end; dead code deleted
- [x] The user has decided what happens to `EXPANSION.md`: kept, moved to `docs/`
- [x] Review done, fixes in a second commit

**Notes**
- Timing, 2026-12-23, all leagues, 48 hours, fresh boards and odds: 19 s, of which the odds took 10 s (59 requests). An
  earlier run spent 14 s on 71 requests.
- The worst case lives in `web/e2e/worst-case.ts`, and answers every API call itself. It broke four things, each fixed: a
  slip's pick ran off a phone's screen, names shattered over five lines on small phones, a large EV ran into its percentage in
  the overview, and one of something was "1 legs".
- `docs/EXPANSION.md` §11 promised a warning on an EV above +25% of the stake with no promo. It had never been built.
- The motion review found nothing to change: every transition is under 300 ms and moves nothing but transforms (the
  progress bar's 250 ms is linear on purpose), hover is gated, reduced motion drops movement.
- `inspect.mjs` still warns that 3 of 15 blocks start on the first desktop screen. That's the order signed off in Sprint 12, with
  the setup above the report.
- The review found the first fixes wanting: the overview's columns no longer lined up, names still broke on 375px phones, and
  a promo leg entered by hand silenced the warning on slips without it. It also found sideways scroll just above 640 wide,
  older than this sprint. Checking a
  width either side of each breakpoint would have caught most of it: `worst-case.spec.ts` now does.
- Lining the columns up pushed the overview's EVs off its card on phones, with every test green, as the card clips what runs past
  it. Looking at the live page found it, in the version already pushed; the spec now measures against the card.
- The overview's row says "check the payout" too, as a phone shows it alone.
- Dead code: one unused import. No unused CSS or modules.
