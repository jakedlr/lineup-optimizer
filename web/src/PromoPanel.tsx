import { useEffect, useMemo, useState } from 'react'
import { getBoardLines, type BoardLine, type PlatformOption, type PromoLeg, type Side } from './api'
import { pick } from './format'
import { Segmented } from './Segmented'
import { positive, type Problem, type Promotion } from './settings'

interface Props {
  platform: PlatformOption
  promotion: Promotion
  onChange: (next: Promotion) => void
  sports: string[]
  hours: number | null
  boardKey: string | null // changes whenever a new board is saved
  /** Why a run can't go, when it's the promotion: said in this card. */
  problem?: Problem | null
}

const MAX_RESULTS = 8
const isHalfPoint = (n: number) => Number.isFinite(n) && Math.abs(n % 1) === 0.5

function matches(line: BoardLine, query: string) {
  const hay = `${line.player} ${line.stat_label} ${line.sport} ${line.matchup}`.toLowerCase()
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => hay.includes(word))
}

function LegPicker({ platform, sports, hours, boardKey, onAdd }: Omit<Props, 'platform' | 'promotion' | 'onChange' | 'problem'> & { platform: string; onAdd: (l: PromoLeg) => void }) {
  // Each fetch result is tagged with what it was fetched for, so stale results are simply ignored.
  const [fetched, setFetched] = useState<{ key: string; lines?: BoardLine[]; error?: string } | null>(null)
  const [query, setQuery] = useState('')
  const [chosen, setChosen] = useState<BoardLine | null>(null)
  const [side, setSide] = useState<Side>('over')
  const [promoLine, setPromoLine] = useState('')
  const [pays, setPays] = useState('') // its multiplier, on a platform whose picks have one
  const [checked, setChecked] = useState(false) // the promo line is checked once it's left or added, not while typed

  const sportsKey = sports.join(',')
  const requestKey = boardKey && sportsKey && hours !== null ? `${boardKey}|${sportsKey}|${hours}` : null
  useEffect(() => {
    if (!requestKey) return
    let live = true
    getBoardLines(platform, sportsKey.split(','), hours!)
      .then((lines) => live && setFetched({ key: requestKey, lines }))
      .catch((e) => live && setFetched({ key: requestKey, error: e instanceof Error ? e.message : String(e) }))
    return () => {
      live = false
    }
  }, [platform, requestKey, sportsKey, hours])

  const current = fetched?.key === requestKey ? fetched : null
  const lines = current?.lines ?? null
  const failed = current?.error ?? null

  const results = useMemo(
    () => (lines && query.trim() ? lines.filter((l) => matches(l, query)).slice(0, MAX_RESULTS) : []),
    [lines, query],
  )

  const pickSide = (l: BoardLine, s: Side) => {
    setSide(s)
    setPays(String(l.multipliers?.[s] ?? ''))
  }

  const choose = (l: BoardLine) => {
    setChosen(l)
    setPromoLine(String(l.line))
    pickSide(l, 'over')
    setChecked(false)
  }

  const lineValue = Number(promoLine)
  const lineOk = promoLine.trim() !== '' && isHalfPoint(lineValue)
  const lineBad = checked && !lineOk
  const paysOk = !chosen?.multipliers || positive(pays) !== null
  const paysBad = checked && !paysOk

  const add = () => {
    setChecked(true)
    if (!chosen || !lineOk || !paysOk) return
    const { multipliers, ...line } = chosen
    onAdd({ ...line, side, line: lineValue, ...(multipliers && { multiplier: positive(pays)! }) })
    setChosen(null)
    setQuery('')
  }

  if (!boardKey) return <p className="muted small">No board to pick promo legs from yet.</p>
  if (failed) return <p className="warn">Couldn't read lines from the board: {failed}</p>

  return (
    <div className="picker">
      <label className="field">
        <span>Find a line on the board</span>
        <input
          type="search"
          placeholder={lines ? `Player or stat, e.g. "embiid points" (${lines.length.toLocaleString('en-US')} lines)` : 'Loading lines…'}
          value={query}
          disabled={!lines}
          onChange={(e) => {
            setQuery(e.target.value)
            setChosen(null)
          }}
        />
      </label>

      {!chosen && query.trim() && lines && (
        results.length === 0 ? (
          <p className="muted small">No lines on the board match. Check the leagues and hours ahead above.</p>
        ) : (
          <ul className="results" aria-label="Board lines">
            {results.map((l) => (
              <li key={`${l.player}|${l.stat_label}|${l.line}|${l.matchup}`}>
                <button type="button" onClick={() => choose(l)}>
                  <span>
                    <strong>{l.player}</strong> · {l.stat_label} {l.line}
                  </span>
                  <span className="muted small">
                    {l.sport} {l.matchup}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )
      )}

      {chosen && (
        <div className="chosen">
          <p>
            <strong>{chosen.player}</strong> · {chosen.stat_label}{' '}
            <span className="muted small">
              board line {chosen.line} · {chosen.sport} {chosen.matchup}
            </span>
          </p>
          <div className="chosen-row">
            <Segmented<Side>
              label="Side"
              value={side}
              options={[
                { value: 'over', label: 'Over' },
                { value: 'under', label: 'Under' },
              ]}
              onPick={(s) => pickSide(chosen, s)}
            />
            <label className="field inline">
              <span>Promo line</span>
              <input
                type="number"
                inputMode="decimal"
                step="0.5"
                value={promoLine}
                aria-invalid={lineBad}
                aria-describedby={lineBad ? 'promo-line-note' : undefined}
                onChange={(e) => setPromoLine(e.target.value)}
                onBlur={() => setChecked(true)}
              />
            </label>
            {chosen.multipliers && (
              <label className="field inline">
                <span>Pays ×</span>
                <input
                  type="number"
                  inputMode="decimal"
                  step="0.01"
                  min="0"
                  value={pays}
                  aria-invalid={paysBad}
                  aria-describedby={paysBad ? 'promo-pays-note' : undefined}
                  onChange={(e) => setPays(e.target.value)}
                />
              </label>
            )}
            <button type="button" className="secondary" onClick={add}>
              Add promo leg
            </button>
          </div>
          {lineBad && (
            <p id="promo-line-note" className="warn">
              Promo lines are half-point lines, e.g. {Math.floor(lineValue || chosen.line)}.5.
            </p>
          )}
          {paysBad && (
            <p id="promo-pays-note" className="warn">
              Enter the multiplier the app shows for this pick, e.g. 1.78.
            </p>
          )}
        </div>
      )}
    </div>
  )
}

export function PromoPanel({ platform, promotion, onChange, sports, hours, boardKey, problem }: Props) {
  const set = (patch: Partial<Promotion>) => onChange({ ...promotion, ...patch })
  const feedPromosApply = promotion.kind !== 'bonus' && promotion.kind !== 'boost'
  const note = promotion.kind !== 'none' && platform.promo_notes[promotion.kind]

  return (
    <section className="promo" aria-labelledby="promo-h">
      <div className="promo-head">
        <h3 id="promo-h" className="label">
          Promos
        </h3>
        <Segmented<Promotion['kind']>
          label="Promo kind"
          value={promotion.kind}
          options={[
            { value: 'none', label: 'None' },
            { value: 'bonus', label: 'Bonus entry' },
            { value: 'boost', label: 'Boost' },
            { value: 'legs', label: 'Promo legs' },
          ].filter((o): o is { value: Promotion['kind']; label: string } => o.value === 'none' || platform.promo_kinds.includes(o.value))}
          onPick={(kind) => set({ kind })}
        />
      </div>

      {promotion.kind === 'bonus' && (
        <p className="muted small">Free entry: your stake isn't returned, so a win pays only the profit. {platform.slip_names.power ?? 'Power'} slips only.</p>
      )}

      {promotion.kind === 'boost' && (
        <>
          <label className="field inline">
            <span>Boost ×</span>
            <input
              type="number"
              inputMode="decimal"
              min="1"
              step="0.1"
              value={promotion.boost}
              onChange={(e) => set({ boost: e.target.value })}
            />
            <span className="muted small">A 25% boost is 1.25: a 6x payout becomes 7.25x.</span>
          </label>
          <p className="muted small">
            An offer can ask for a number of picks, one sport or a least payout, and limit the stake. The run doesn't check those.
          </p>
        </>
      )}

      {promotion.kind === 'legs' && (
        <>
          <p className="muted small">A pick the app offers at a better line or payout. A slip holds at most one.</p>
          {promotion.legs.length > 0 && (
            <ul className="promo-legs" aria-label="Promo legs">
              {promotion.legs.map((l, i) => (
                <li key={`${l.player}|${l.stat_label}|${l.side}|${l.line}`}>
                  <span>{`${l.player} · ${pick(l)}${l.multiplier ? ` · ${l.multiplier.toFixed(2)}x` : ''}`}</span>
                  <span className="muted small">
                    {l.sport} {l.matchup}
                  </span>
                  <button
                    type="button"
                    className="link"
                    aria-label={`Remove ${l.player} ${pick(l)}`}
                    onClick={() => set({ legs: promotion.legs.filter((_, j) => j !== i) })}
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
          <LegPicker
            platform={platform.id}
            sports={sports}
            hours={hours}
            boardKey={boardKey}
            onAdd={(leg) => set({ legs: [...promotion.legs, leg] })}
          />
        </>
      )}

      {note && <p className="muted small">{note}</p>}

      {problem?.field === 'promotion' && <p className="warn small">{problem.text}</p>}

      {platform.feed_promos && (
        <label className="check">
          <input
            type="checkbox"
            checked={promotion.feedPromos && feedPromosApply}
            disabled={!feedPromosApply}
            onChange={(e) => set({ feedPromos: e.target.checked })}
          />
          <span>
            Include promo lines from the board <span className="muted small">(e.g. {platform.feed_promos})</span>
            {!feedPromosApply && <span className="muted small"> · not used with a bonus or boost</span>}
          </span>
        </label>
      )}
    </section>
  )
}
