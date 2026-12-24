# Config overrides

Drop an edited copy of any of these files here to use it instead of the built-in one:

`payouts.json` · `books.json` · `stats.json` · `teams.json` · `aliases.json` ·
`platforms.json` · `sleeper_payouts.json` · `underdog_payouts.json`

(`underdog_payouts.json` holds `payout_factor`, the share of Underdog's shown payout that EV counts on.)

Start from the file of the same name in the project root. Files here are ignored by git.
The Docker app mounts this folder read-only, and the CLI reads it too. Changes apply on the next run, so
there's no rebuild or restart.
