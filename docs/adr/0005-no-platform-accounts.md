# The app never uses the user's platform accounts

This matters most for platforms that come later (`docs/EXPANSION.md` §12). Betr's board needs a login, and Chalkboard's and Boom's need their phone apps. We read only what a platform serves without an account. Betr's board is uploaded from the user's own browser, and platforms that can't be read get a slip check instead. A token would tie automated requests to an account holding the user's money and promos, and a leaked one could be used to act as him.

## Consequences

- Betr will never be fresher than the last upload, and auto runs will skip it once it is stale.
- Uploads that contain request headers are refused, so a token can't be saved by accident.
- A bot challenge is treated as "no". We don't solve or work around it.
