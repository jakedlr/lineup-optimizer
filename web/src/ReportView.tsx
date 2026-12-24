import { Fragment } from 'react'
import { AlertNote } from './AlertNote'
import type { AlertOutcome, Leg, PlatformReport, Report, Slip } from './api'
import {
  ago,
  bookAbbr,
  counted,
  minutesSince,
  money,
  pct,
  pick,
  sentence,
  signedMoney,
  signedPct,
  signOf,
  slipName,
  STALE_MINUTES,
  times,
} from './format'
import { Segmented } from './Segmented'
import type { Settings } from './settings'
import { useNow } from './useNow'

type SlipFilter = Pick<Settings, 'slipType' | 'slipSize'>

interface Props extends SlipFilter {
  /** The platform's part of the report. */
  entry: PlatformReport
  top: number
  onFilter: (f: Partial<SlipFilter>) => void
  /** No longer the latest word: a run is going, or one failed since. The report dims. */
  stale?: boolean
  /** A run is going that will replace it. */
  busy?: boolean
  /** The report the page opened on: it is simply there, without the fade a new result arrives with. */
  opened?: boolean
}

/** Green for a gain, nothing for a figure that prints as zero. */
const signClass = (s: -1 | 0 | 1, below: string) => (s > 0 ? 'pos' : s < 0 ? below : '')

/** The run settings a report was made with, as one line: "$10 stake · worst-case devig · NFL, NBA · next 24 h". */
function settingsLine(s: Report['settings']) {
  const devig = s.devig === 'worst' ? 'worst-case devig' : `${s.devig} devig`
  return [`${money(s.stake)} stake`, devig, s.sports.join(', '), `next ${s.hours} h`].join(' · ')
}

function stamp(d = new Date()) {
  const p = (n: number) => String(n).padStart(2, '0') // taste-skill-ignore: a timestamp in the file name
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}-${p(d.getMinutes())}`
}

function download(report: Report) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = `ppopt-report-${stamp()}.json`
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}

/** Whether picks here each pay their own multiplier (GLOSSARY: Pick multiplier), rather than all alike. */
const paysPerPick = (p: PlatformReport) => p.legs.some((l) => l.multiplier !== 1)

function LegLine({ leg, pays }: { leg: Leg; pays: boolean }) {
  return (
    <li className="slip-leg">
      <span className="num">{pct(leg.prob)}</span>
      <span className="tag">{leg.sport}</span>
      <span className="muted">{leg.matchup}</span>
      <span className="who" title={leg.player}>
        {leg.player}
      </span>
      <span className="pick">
        {pick(leg)}
        {pays && <span className="pays num muted">{times(leg.multiplier)}</span>}
        {leg.promo_type && <span className="badge">{leg.promo_type}</span>}
      </span>
    </li>
  )
}

/** Above this share of the stake, an EV no promo explains is likelier a payout that changed than a find. */
const TOO_GOOD = 0.25

/** Whether a slip's EV looks too good: a promo, on the run or in the slip, is reason enough for a high one. */
const tooGood = (s: Slip, promo: string | null) => s.ev_pct > TOO_GOOD && !promo && !s.legs.some((l) => l.promo_type)

function BestSlips({ entry: report, slipType, slipSize, onFilter }: Pick<Props, 'entry' | 'slipType' | 'slipSize' | 'onFilter'>) {
  const sizes = [...new Set(report.slips.map((s) => s.size))].sort()
  const pays = paysPerPick(report)
  // The types this run has, by the platform's own names, and the one filtered to even when it has none.
  const types = (['power', 'flex'] as const).flatMap((t) => {
    const name = report.slips.find((s) => s.type === t)?.name ?? (t === slipType ? sentence(t) : null)
    return name ? [{ value: t, label: name }] : []
  })
  const largest = Math.max(6, ...sizes)
  const shown = report.slips.filter(
    (s) => (slipType === 'all' || s.type === slipType) && (slipSize === 'all' || s.size === slipSize),
  )
  return (
    <section aria-labelledby="slips-h" className="block">
      <div className="block-head">
        <h3 id="slips-h">Best Slips</h3>
        {report.slips.length > 0 && (
          <div className="filters">
            <Segmented<SlipFilter['slipType']>
              label="Slip type"
              value={slipType}
              options={[{ value: 'all', label: 'All' }, ...types]}
              onPick={(v) => onFilter({ slipType: v })}
            />
            <Segmented<'all' | number>
              label="Slip size"
              value={slipSize}
              options={[{ value: 'all', label: 'All' }, ...Array.from({ length: largest - 1 }, (_, i) => i + 2).map((n) => ({ value: n, label: String(n) }))]}
              onPick={(v) => onFilter({ slipSize: v })}
            />
          </div>
        )}
      </div>
      {report.slips.length === 0 ? (
        <p className="muted">None: not enough distinct games.</p>
      ) : shown.length === 0 ? (
        <p className="muted">
          No slips match this filter.{sizes.length > 0 && ` This run has sizes ${sizes.join(', ')}.`}
        </p>
      ) : (
        <div className="slips">
          {shown.map((s) => (
            <article key={`${s.type}${s.size}`} className="slip">
              <header>
                <h4>{slipName(s)}</h4>
                <span className={`num ${signClass(signOf(s.ev, 2), 'neg')}`}>{signedMoney(s.ev)}</span>
                <span className="muted num small">{signedPct(s.ev_pct)}</span>
              </header>
              {tooGood(s, report.promo) && (
                <p className="warn small slip-note">Unusually high: check the payout in the app before entering.</p>
              )}
              <ul>
                {s.legs.map((l) => (
                  <LegLine key={`${l.game}|${l.player}|${l.stat}|${l.side}`} leg={l} pays={pays} />
                ))}
              </ul>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}

const bookPrice = (p: number) => (p * 100).toFixed(1)

function TopLegs({ entry: report, top }: { entry: PlatformReport; top: number }) {
  const legs = report.legs.slice(0, top)
  const ref = report.ref_slip
  const pays = paysPerPick(report)
  // Where a missed Flex pick still pays (Underdog), neither is there one product: its bar is a pick's that pays 1x.
  const atPar = pays && report.payout_factor != null
  // What clearing the reference slip takes. Where picks pay their own multipliers there's no one probability to beat.
  const bar = ref && { name: `${slipName(ref)} break-even`, at: atPar ? `${pct(ref.break_even)} at 1x` : pays ? `prob × pays of ${ref.break_even.toFixed(3)}` : pct(ref.break_even) }
  // Clears as its edge figure reads: a "0.0%" is break-even, which clears; a leg with no edge doesn't.
  const clears = (l: Leg) => l.edge !== undefined && signOf(l.edge, 1, 100) >= 0
  const firstBelow = legs.findIndex((l) => !clears(l))
  // Every book that priced a leg, in one order, so each keeps its own column of figures.
  const books = [...new Set(report.legs.flatMap((l) => Object.keys(l.books)))].sort()
  return (
    <section aria-labelledby="legs-h" className="block">
      <h3 id="legs-h">Top Legs</h3>
      {report.legs.length === 0 ? (
        <p className="muted">No legs priced in this window.</p>
      ) : (
        <>
          <p className="muted small">
            {report.legs.filter(clears).length.toLocaleString('en-US')} of {counted(report.legs.length, 'leg')} clear the {bar && (pays ? `${bar.name}: ${bar.at}` : `${bar.name} (${bar.at})`)}
          </p>
          <div className="table-wrap">
            <table className="legs-table">
              <thead>
                <tr>
                  <th className="num">Edge</th>
                  <th className="num">Prob</th>
                  <th className="c-sport">Sport</th>
                  <th className="c-matchup">Matchup</th>
                  <th>Player</th>
                  <th>Pick</th>
                  {pays && <th className="num c-pays">Pays</th>}
                  <th className="c-books">
                    <span className="visually-hidden">Books: </span>
                    {books.map((b) => (
                      <span key={b} className="book num">
                        {bookAbbr(b)}
                      </span>
                    ))}
                  </th>
                  <th>Notes</th>
                </tr>
              </thead>
              <tbody>
                {legs.map((l, i) => {
                  const notes = [
                    l.promo_type && `${l.promo_type}${l.modelled ? ' (modelled)' : ''}`,
                    l.same_game && 'same game',
                    l.disagreement >= 0.03 && `books differ ${(l.disagreement * 100).toFixed(1)}%`,
                  ].filter((n): n is string => !!n)
                  const priced = books.filter((b) => b in l.books).map((b) => `${bookAbbr(b)} ${bookPrice(l.books[b])}`)
                  return (
                    <Fragment key={`${l.game}|${l.player}|${l.stat}|${l.side}|${l.line}`}>
                      {i === firstBelow && (
                        <tr className="below-row">
                          <td colSpan={pays ? 9 : 8}>
                            Below the {bar && `${bar.name}, ${bar.at}`} per leg
                          </td>
                        </tr>
                      )}
                      <tr>
                        {l.edge === undefined ? (
                          <td className="num c-edge muted">—</td>
                        ) : (
                          <td className={`num c-edge ${signClass(signOf(l.edge, 1, 100), 'muted')}`}>{signedPct(l.edge)}</td>
                        )}
                        <td className="num c-prob">{pct(l.prob)}</td>
                        <td className="c-sport">{l.sport}</td>
                        <td className="nowrap c-matchup">{l.matchup}</td>
                        <td className="c-player">
                          <span className="who">{l.player}</span>
                          <span className="sub">
                            {l.sport} · {l.matchup}
                          </span>
                        </td>
                        <td className="c-pick">{pick(l)}</td>
                        {pays && <td className="num c-pays">{times(l.multiplier)}</td>}
                        <td className="nowrap muted small c-books">
                          {books.map((b) =>
                            b in l.books ? (
                              <span key={b} className="book num">
                                {bookPrice(l.books[b])}
                              </span>
                            ) : (
                              <span key={b} className="book num">
                                –
                              </span>
                            ),
                          )}
                        </td>
                        <td className="muted small c-notes">{notes.join(', ')}</td>
                        <td className="c-meta">{[pays && `pays ${times(l.multiplier)}`, l.sport, l.matchup, ...priced, ...notes].filter(Boolean).join(' · ')}</td>
                      </tr>
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}

function Unpriced({ entry: report }: { entry: PlatformReport }) {
  const counts = Object.entries(report.unmatched).sort((a, b) => b[1] - a[1])
  const total = counts.reduce((n, [, c]) => n + c, 0)
  return (
    <section aria-labelledby="unpriced-h" className="block">
      <h3 id="unpriced-h">Unpriced</h3>
      {total === 0 ? (
        <p className="muted">Every line in the window was priced.</p>
      ) : (
        <>
          <p className="muted small">{counted(total, 'line')} on the board had no usable two-sided book price.</p>
          <ul className="counts">
            {counts.map(([reason, n]) => (
              <li key={reason}>
                <span className="num">{n.toLocaleString('en-US')}</span> {reason}
              </li>
            ))}
          </ul>
          <details>
            <summary>Show lines</summary>
            <div className="table-wrap">
              <table className="unpriced-table">
                <tbody>
                  {report.unmatched_lines.map((u, i) => (
                    <tr key={i}>
                      <td>{u.sport}</td>
                      <td className="nowrap u-player">{u.player}</td>
                      <td>{u.stat}</td>
                      <td className="num">{u.line}</td>
                      <td className="muted small u-reason">{u.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  )
}

function Age({ at }: { at: string }) {
  const minutes = minutesSince(at, useNow())
  return <span className={minutes > STALE_MINUTES ? 'warn' : undefined}>{ago(minutes)}</span>
}

interface HeadProps {
  report: Report
  /** Which run it came from: "Auto run · 14:15", "Run · 14:08", "Previous run · 09:53". */
  label: string
  /** When that run started, for the report's age. */
  at: string
  /** How this run's alert went, when it sent one and the server has said. */
  alert?: AlertOutcome | null
}

/** What holds for the whole run: which one, how old, its settings, its download, and what went wrong at the books. */
export function ReportHead({ report, label, at, alert }: HeadProps) {
  return (
    <>
      <div className="report-head">
        <p className="muted small">
          <span className="run-mark">{label}</span>
          {' · '}
          <Age at={at} />
          {' · '}
          <span>{settingsLine(report.settings)}</span>
          {/* A failed alert is set on its own line below (index.css), so it never runs into the settings. */}
          {alert && (alert.sent ? <> · <AlertNote alert={alert} /></> : <AlertNote alert={alert} />)}
        </p>
        <button type="button" className="secondary small" onClick={() => download(report)}>
          Download JSON
        </button>
      </div>
      <Warnings of={report.warnings} />
    </>
  )
}

function Warnings({ of }: { of: string[] }) {
  if (of.length === 0) return null
  return (
    <ul className="warnings">
      {of.map((w) => (
        <li key={w}>{w}</li>
      ))}
    </ul>
  )
}

/** One platform's part of a report: its best slips, its legs, and the lines nothing priced. */
export function ReportView({ entry, top, slipType, slipSize, onFilter, stale, busy, opened }: Props) {
  return (
    <div className="report" data-stale={stale ? '' : undefined} aria-busy={busy || undefined} data-opened={opened ? '' : undefined}>
      <Warnings of={entry.warnings} />
      {entry.status === 'ok' ? (
        <>
          <BestSlips entry={entry} slipType={slipType} slipSize={slipSize} onFilter={onFilter} />
          <TopLegs entry={entry} top={top} />
        </>
      ) : (
        <p>{sentence(entry.reason)}</p>
      )}
      {entry.status !== 'failed' && <Unpriced key={entry.id} entry={entry} />}
    </div>
  )
}
