# Glossary

**Platform**: A pick'em operator whose slips the app values: PrizePicks, Sleeper or Underdog.
_Avoid_: site, app, book, operator

**Sportsbook**: A bookmaker whose two-sided odds give a leg its probability: FanDuel or DraftKings. Never a platform.
_Avoid_: book (in anything the user reads)

**Game**: One contest between two teams in one sport, starting inside the run's time window. Legs from the same game are correlated, so a slip holds at most one leg per game.

**Matchup**: The two teams playing a game, with no home/away distinction. Its human-readable form, the *matchup label*, lists the teams' abbreviations alphabetically, e.g. `CHI vs NE`.

**Leg**: A single pick on one **platform** (player, stat, line, over/under) together with its true win probability derived from **sportsbook** odds and its **pick multiplier**.

**Pick multiplier**: What one pick contributes to a slip's payout on platforms that price picks individually. 1.0 where every pick pays alike.
_Avoid_: odds, price

**Edge**: A leg's win probability minus the probability at which it breaks even on its platform. Edges compare across platforms.

**Promo**: A bonus entry, a payout boost, or promo legs. At most one kind per **platform** per run, chosen for that run and never saved.
_Avoid_: promotion

**Promo leg**: A leg at a better line or multiplier than the platform's usual one, either found in a platform's feed or entered manually. A slip holds at most one.

**Slip**: An entry on one **platform**, played as either Power (all legs must hit) or Flex (partial payouts), valued by its expected value at the chosen stake. Platforms have their own names for the two, such as Max on Sleeper and Standard on Underdog for Power.

**Guaranteed payout**: What a platform pays a slip whatever other players do. Where a pool prize could pay more, only the guaranteed payout counts towards EV.

**Payout factor**: The share of its nominal payout an *estimated* platform is assumed to pay, because its real payout depends on other players.

**Estimated**: Said of a platform whose EV rests on a payout factor or an unconfirmed payout rule.

**Board**: A snapshot of the lines one **platform** is offering at a moment in time. A run fetches a fresh one, or reuses one fetched under a minute ago unless it asks for fresh odds; when that fetch fails, the platform's last saved board is the fallback. Lines move, so a board goes stale; legs are only ever drawn from the current board.
_Avoid_: projections, slate

**Partner feed**: PrizePicks' partner projections endpoint, the board's usual source. It carries the same lines as the board in the PrizePicks app without its bot protection.

**Devig method**: A rule for removing the sportsbook's margin from a two-sided market to get true probabilities: *multiplicative*, *additive*, *power* or *Shin*. On a two-way market Shin and additive agree.

**Worst-case devig**: The default way legs are priced: each leg is priced under every devig method and keeps the lowest win probability for the side it is played on. It is a property of a leg, not of a single market. On a leg's more likely side it is usually the same as multiplicative.

**Run**: One pricing of every switched-on platform's board against the sportsbooks with the chosen settings, ending in a report or a failure. Every run recalculates; nothing about a run's result is reused. A run asks each sportsbook, once, only for markets that could price a line or promo leg on one of the boards. Only one run goes at a time; a run asked for while another is going is refused.

**Overview**: The list of platforms in a report, one row each, with the platform's best slip or what it needs.

**Odds cache**: Sportsbook responses kept for one minute and reused by later runs. A run whose every sportsbook request is answered from it is a *cached run*; a run that fetched anything live is a *fresh run*. Only a finished fresh run (or any failed run) raises a run notification.

**Pacing**: How fast a run may send requests to one sportsbook: how many at once and how far apart. Each sportsbook is paced on its own. A sportsbook that pushes back is *rate-limited* and falls back to one request at a time, slowly, for the rest of the run. Board requests to the partner feed are paced too: one at a time, across runs, backing off like a sportsbook's.

**Run settings**: The saved choices every run starts from: platforms, leagues, stake, hours ahead, devig method and reference slip. Shared by manual and auto runs. Promos and fresh odds are per run and never part of them.

**Auto run**: A run the app starts by itself on the quarter hour (:00, :15, :30, :45) while *auto runs* are switched on, whether or not the page is open. When every platform's board fetch fails, auto runs switch off.

**Alert**: The push an auto run sends to the user's phone through ntfy when it ends, carrying a priority, a title and the six best legs, one per game, each on the platform where its edge is best. Only auto runs send alerts; manual runs raise only a run notification.
_Avoid_: push, ping

**Alert tier**: A level an alert can be sent at, met when enough legs on one **platform** reach its edge threshold: *medium* (ntfy priority 3) or *high* (priority 4). Each can be switched off. An auto run meeting neither, or meeting a tier with no qualifying leg that platform didn't have at the last alert delivered to the same topic, alerts at priority 1: legs dropping out (their games started, or part or all of the platform's board couldn't be fetched) leave a tier unchanged, and coming back after a failed fetch doesn't make them new.

**Qualifying leg**: A leg whose edge meets an alert tier's threshold. At most one per game and one **promo leg** count, and only legs on the same platform count together, so a count of qualifying legs is a slip that could be played.

**Run notification**: The alert that a run has ended: a pop-up in the page, and while the tab is in the background, a mark on the tab and (when allowed) a system notification.
