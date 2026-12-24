import type { ReactNode } from 'react'
import type { PlatformOption, PlatformReport, Slip } from './api'
import { ago, counted, minutesSince, promoBehind, sentence, signedMoney, signedPct, signOf, slipName, STALE_MINUTES, tooGood } from './format'
import { useNow } from './useNow'

/** A platform's line in the overview: what the shown report says of it, if anything. */
export interface Row {
  id: string
  name: string
  entry: PlatformReport | null
  best: Slip | null
}

const bestOf = (p: PlatformReport) => p.slips.reduce<Slip | null>((a, b) => (a && a.ev_pct >= b.ev_pct ? a : b), null)

/**
 * The overview's rows: those with a slip first, best EV on top, then the rest in the engine's order. A platform chosen
 * for the next run but not in this report has a row too. The order comes from the report alone, so it holds until the
 * next one arrives.
 */
export function overviewRows(entries: PlatformReport[], known: PlatformOption[], chosen: string[]): Row[] {
  const rows = entries.map((entry): Row => ({ id: entry.id, name: entry.name, entry, best: bestOf(entry) }))
  const missing = known
    .filter((p) => chosen.includes(p.id) && !entries.some((e) => e.id === p.id))
    .map((p): Row => ({ id: p.id, name: p.name, entry: null, best: null }))
  const playable = rows.filter((r) => r.best).sort((a, b) => b.best!.ev_pct - a.best!.ev_pct)
  return [...playable, ...rows.filter((r) => !r.best), ...missing]
}

/** The run a report came from: when it started, and the platforms it was asked for. */
export interface Ran {
  at: string
  platforms: string[]
}

/** Older than this when the run began, a board wasn't fetched for it: the run fell back on a saved one. */
const REUSED_MINUTES = 2

/** How a platform stands, in words. Its board is named only when the run didn't fetch it: else it's as old as the run. */
function State({ row, ran }: { row: Row; ran: Ran | null }) {
  const now = useNow()
  const { entry } = row
  if (!entry) return <>{!ran ? 'No run yet' : ran.platforms.includes(row.id) ? 'New board: run again' : 'Not in this run'}</>
  if (entry.status !== 'ok') return <>{sentence(entry.reason)}</>
  const { board } = entry
  const before = board && ran ? minutesSince(board.saved_at, Date.parse(ran.at)) : 0
  return (
    <>
      {`${counted(entry.legs.length, 'leg')} priced`}
      {board && (board.source === 'uploaded' || before >= REUSED_MINUTES) && (
        <>
          {' · '}
          <span className={before > STALE_MINUTES ? 'warn' : undefined}>
            {`board ${board.source} ${ago(minutesSince(board.saved_at, now))}`}
          </span>
        </>
      )}
      {row.best && tooGood(row.best, entry.promo) && (
        <>
          {' · '}
          <span className="warn">check the payout</span>
        </>
      )}
    </>
  )
}

interface Props {
  rows: Row[]
  /** The platform whose detail is open. */
  open: string
  /** The run whose report is shown (null: no run has finished yet). */
  ran: Ran | null
  stale: boolean
  busy: boolean
  /** The run's own line: which one, how old, its settings, its download. */
  children?: ReactNode
}

/** The promo a row's EV counts on. */
const promoOf = (r: Row) => r.best && promoBehind(r.best, r.entry?.promo ?? null)

/** One row per platform, each a link that opens it. */
export function Overview({ rows, open, ran, stale, busy, children }: Props) {
  return (
    <section className="overview" aria-labelledby="overview-h" aria-busy={busy || undefined}>
      <h2 id="overview-h">Overview</h2>
      {children}
      <ul className="overview-rows" data-stale={stale ? '' : undefined}>
        {rows.map((r, i) => (
          <li key={r.id}>
            <a
              href={`#${r.id}`}
              className="overview-row"
              aria-current={r.id === open || undefined}
              data-best={i === 0 && r.best ? '' : undefined}
            >
              <span className="o-name">
                {r.name}
                {r.entry?.estimated && <span className="badge">Estimated</span>}
              </span>{' '}
              {r.best ? (
                <>
                  <span className="o-slip">
                    {slipName(r.best)}
                    {promoOf(r) && <span className="badge">{promoOf(r)}</span>}
                  </span>{' '}
                  <span className={`o-ev num ${['neg', '', 'pos'][signOf(r.best.ev, 2) + 1]}`}>{signedMoney(r.best.ev)}</span>{' '}
                  <span className="o-pct num muted">{signedPct(r.best.ev_pct)}</span>{' '}
                </>
              ) : (
                r.entry?.status === 'ok' && <span className="o-slip muted">No slip: not enough distinct games</span>
              )}
              <span className="o-state muted small" data-wide={r.best || r.entry?.status === 'ok' ? undefined : ''}>
                <State row={r} ran={ran} />
              </span>
              <svg className="o-go" width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
                <path d="m4.5 2.5 3.5 3.5-3.5 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </a>
          </li>
        ))}
      </ul>
    </section>
  )
}
