# One engine prices every platform

The app grows from PrizePicks to several pick'em platforms: Sleeper and Underdog first, others later (`docs/EXPANSION.md` §12). Each platform is one adapter that turns its board into lines, plus an entry in `platforms.json` naming one of three payout models; pricing, slip building and the report are shared, and sportsbook odds are fetched once per run for all boards. A platform that fails is a warning on its row, never a failed run.

EV counts only what a platform guarantees. Several platforms in California pay "the guaranteed payout or a pool prize, whichever is higher"; the pool prize depends on opponents we can't see, so it is ignored. Underdog's Champions has no guarantee, so its payout is scaled by an adjustable factor and labelled estimated.

## Considered options

- **A separate tool per platform**: no shared odds fetch, and no way to compare.
- **Modelling pool prizes**: needs other entrants' skill and pool sizes, which no platform publishes.
- **A paid odds feed carrying the platforms' lines**: none found carries all of them, and cost had already ruled one out.
