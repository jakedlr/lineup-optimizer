import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import {
  ApiError,
  fetchBoard,
  getBoards,
  getLatest,
  message,
  putAuto,
  putBoard,
  runReport,
  RunFailed,
  watchRun,
  type AlertOutcome,
  type AutoState,
  type Boards,
  type Report,
  type RunHead,
  type StartedBy,
} from './api'
import { AlertNote } from './AlertNote'
import { AlertsPanel } from './AlertsPanel'
import { AutoRunsSwitch, NextRun } from './AutoRunsSwitch'
import { BoardPanel } from './BoardPanel'
import { clock, minutesSince, runLabel, sentence, STALE_MINUTES } from './format'
import { Overview, overviewRows } from './Overview'
import { ReportHead, ReportView } from './ReportView'
import { PromoPanel } from './PromoPanel'
import { advance, type Shown } from './progress'
import { RunProgressBar } from './RunProgressBar'
import { RunToast } from './RunToast'
import { count, DEFAULT_TOP, isProblem, NO_PROMOTION, positive, toRun, type Promotion } from './settings'
import { Segmented } from './Segmented'
import { SettingsPanel, SettingsPlaceholder } from './SettingsPanel'
import { sendSystemNotice } from './systemNotify'
import { applyTheme, loadTheme, watchSystemTheme, type Theme } from './theme'
import { useRunNotifier } from './useRunNotifier'
import { useAlertSettings } from './useAlertSettings'
import { namePlatform, usePlatformHash } from './usePlatformHash'
import { useRunSettings } from './useRunSettings'
import { useServerStatus, type Engine, type StatusHandler } from './useServerStatus'

const ENGINE_LABEL: Record<Engine, string> = {
  checking: 'Checking engine…',
  online: 'Engine online',
  offline: 'Engine offline: retrying',
}

/** Run, while this page's run goes: how far along it is, once the sportsbook requests are planned (never 100%). */
const runningLabel = (p: Shown | null) => (p && p.total > 0 ? `Running… ${Math.min(p.percent, 99)}%` : 'Running…')

/** The product's mark: an entry slip with its picks, drawn in ink. */
function SlipMark() {
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
      <path
        d="M6 3.5h16a1.5 1.5 0 0 1 1.5 1.5v6.2a2.8 2.8 0 0 0 0 5.6V23a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 23v-6.2a2.8 2.8 0 0 0 0-5.6V5A1.5 1.5 0 0 1 6 3.5Z"
        stroke="currentColor"
        strokeWidth="1.6"
      />
      <path d="m9 9.5 1.6 1.6L13.5 8M9 17.5l1.6 1.6 2.9-3.1" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M16 9.5h3.5M16 17.5h3.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

/** A run as the server names it. Its id is null only for a run recorded before runs had ids. */
type RunRef = { id: string | null; started_by: StartedBy; started_at: string }

/** The same run: by id, or for a run from before ids, by when it started. */
const same = (a: RunRef, b: RunRef | null | undefined) =>
  !!b && (a.id !== null && b.id !== null ? a.id === b.id : a.started_at === b.started_at)

/** Runs go one at a time, so the server's start times order them. */
const after = (a: RunRef, b: RunRef) => Date.parse(a.started_at) > Date.parse(b.started_at)

/**
 * The run going now as this page follows it: its own (`run` is null until the server names it), or one it watches
 * (an auto run, or a run from another page). `lost` is set when its stream ended before the run's end arrived: the
 * first look at the server asked after `lost.since` says what became of it. `over`: the server said none is going,
 * so it isn't watched again, even while a look still names it.
 */
interface Going {
  own: boolean
  run: RunHead | null
  lost?: { since: number; over: boolean }
}

type Outcome = { report: Report } | { error: string; stopped?: boolean }

/** Why Run is held while a run this page didn't start is going. */
const heldFor = (run: RunHead) =>
  `${run.started_by === 'auto' ? 'Auto run' : 'Run from another page'} going (started ${clock(run.started_at)})…`

/** What the page says of its own run when the server stopped it after this page's stream to it dropped. */
const STOPPED = 'the run was stopped: this page lost its connection to it'

/**
 * Opening a platform, or going back, keeps the reader's place: what opened is brought into view if it isn't, and on a
 * phone, where the detail and the overview take each other's place, focus goes to the one that is now there.
 */
function useFollowChoice(root: RefObject<HTMLElement | null>, chosen: string | null) {
  const was = useRef(chosen)
  useLayoutEffect(() => {
    const before = was.current
    if (before === chosen) return
    was.current = chosen
    const row = (id: string | null) => root.current?.querySelector<HTMLElement>(`.overview-row[href="#${id}"]`) ?? null
    const heading = root.current?.querySelector<HTMLElement>('.detail-head h2') ?? null
    const drawn = (el: HTMLElement | null) => !!el && el.getClientRects().length > 0
    const swapped = drawn(row(chosen ?? before)) !== drawn(heading)
    const now = chosen ? heading : row(before)
    if (swapped) now?.focus({ preventScroll: true })
    if (chosen || swapped) now?.scrollIntoView?.({ block: 'nearest' })
  }, [root, chosen])
}

function App() {
  const [boards, setBoards] = useState<Boards | undefined>(undefined)
  const [uploading, setUploading] = useState(false)
  const [fetching, setFetching] = useState<string | null>(null) // the platform whose board is being fetched, outside a run
  const [fetchErrors, setFetchErrors] = useState<Record<string, string>>({}) // why a platform's last such fetch failed
  const [going, setGoing] = useState<Going | null>(null)
  // The report shown, with the run it came from; `opened` when it is the one the page opened on (it arrives unfaded).
  const [report, setReport] = useState<{ report: Report; by: StartedBy; at: string; id: string | null; opened: boolean } | null>(null)
  const [failure, setFailure] = useState<{ error: string; label: string; id: string | null } | null>(null)
  // Whether the page knows what it opens on: the server has said (and sent the latest report it names), or a run
  // followed here has ended. "No report yet" waits for that, or for a look the server leaves unanswered, so it never
  // flashes on a normal load and never leaves the report area blank.
  const [opened, setOpened] = useState(false)
  // How the latest recorded run's alert went, as the server last said (null while none, or still sending).
  const [latestAlert, setLatestAlert] = useState<{ id: string; alert: AlertOutcome } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refused, setRefused] = useState<string | null>(null)
  const { options, settings, change, sync: syncSettings, loadError, saveError, savedAt } = useRunSettings()
  const alerts = useAlertSettings()
  const [noCache, setNoCache] = useState(false)
  const [promos, setPromos] = useState<Record<string, Promotion>>({}) // by platform; one with none set has none
  const [hash, closePlatform] = usePlatformHash()
  const [progress, setProgress] = useState<Shown | null>(null)
  const [auto, setAuto] = useState<AutoState | null>(null)
  const [autoError, setAutoError] = useState<string | null>(null)
  const [theme, setTheme] = useState<Theme>(loadTheme)
  const notifier = useRunNotifier({ onHidden: settings?.notify ? sendSystemNotice : undefined })

  // What the page knows of the server's runs, kept in refs so a status answer is judged against the latest.
  const goingRef = useRef<Going | null>(null)
  const watching = useRef<AbortController | null>(null)
  const shown = useRef<RunRef | null | undefined>(undefined) // the newest run whose end is shown; undefined until opened
  const autoBusy = useRef(false)
  const autoQuietThrough = useRef(0) // status answers asked at or before this were asked before the switch changed

  useEffect(() => applyTheme(theme), [theme])
  useEffect(() => (theme === 'system' ? watchSystemTheme() : undefined), [theme])

  const begin = (g: Going | null) => {
    goingRef.current = g
    setGoing(g)
  }

  /** Show how a run ended, marked with how and when it started. */
  const show = useCallback((run: Omit<RunRef, 'id'> & { id?: string | null }, outcome: Outcome, opening = false) => {
    const label = runLabel(run.started_by, run.started_at)
    const id = run.id ?? null
    if ('report' in outcome) {
      setReport({ report: outcome.report, by: run.started_by, at: run.started_at, id, opened: opening })
      setFailure(null)
    } else {
      setFailure({ error: outcome.error, label, id })
    }
  }, [])

  const refreshBoard = () =>
    getBoards()
      .then(setBoards)
      .catch(() => {})

  const onStatus = useRef<StatusHandler>(() => {})
  const status = useServerStatus(onStatus)

  /** A run followed here has ended: show it, raise the run notification (not for a stopped run), and look again. */
  const end = (run: RunRef | null, outcome: Outcome) => {
    watching.current = null
    if (run) shown.current = run
    setOpened(true)
    show(run ?? { started_by: 'manual', started_at: new Date().toISOString() }, outcome)
    if ('report' in outcome) notifier.notify({ ok: true, report: outcome.report })
    else if (!outcome.stopped) notifier.notify({ ok: false, error: outcome.error })
    begin(null)
    void refreshBoard() // the run saved the board it fetched
    status.look()
  }

  /**
   * The run's stream ended before the run did: hold Run, and let the next look say what became of it. A dropped stream
   * waits for the next poll (no retrying in a tight loop while the network is down); a run the server says is `over`
   * is looked for at once.
   */
  const lose = (over: boolean) => {
    watching.current = null
    begin({ ...goingRef.current!, lost: { since: status.asked(), over } })
    if (over) status.look()
  }

  /** Watch a run from where it is now to its end: one this page didn't start, or its own after its stream dropped. */
  const attach = (run: RunHead, own: boolean) => {
    const ctrl = new AbortController()
    watching.current = ctrl
    begin({ own, run })
    setProgress(null)
    setRefused(null)
    let watched = run
    const onRun = (h: RunHead) => {
      watched = h
      begin({ own: own && h.id === run.id, run: h }) // a run that began since the look is someone else's
    }
    watchRun({ onRun, onProgress: (p) => setProgress((prev) => advance(prev, p)), onBoard: (p, b) => setBoards((all) => ({ ...all, [p]: b })) }, ctrl.signal)
      .then((next) => {
        if (ctrl.signal.aborted) return
        if (next) end(watched, { report: next })
        else lose(true) // none going any more: the next look finds how it ended
      })
      .catch((e) => {
        if (ctrl.signal.aborted) return
        if (e instanceof RunFailed) end(watched, { error: e.message, stopped: e.stopped })
        else lose(false)
      })
  }

  /** Show the latest run the server recorded, unless a newer one has been shown since it was asked for. */
  const showLatest = (quietly: boolean) =>
    getLatest()
      .then((entry) => {
        if (!entry || !same(entry, shown.current)) return
        show(entry, entry.report ? { report: entry.report } : { error: entry.error }, quietly)
        const { id, alert } = entry
        const told = id && alert ? { id, alert } : null
        if (told) setLatestAlert((was) => (JSON.stringify(was) === JSON.stringify(told) ? was : told))
        if (!quietly) notifier.notify(entry.report ? { ok: true, report: entry.report } : { ok: false, error: entry.error })
      })
      .catch(() => {})

  const handleStatus: StatusHandler = (answer, seq) => {
    if (!autoBusy.current && seq > autoQuietThrough.current) setAuto(answer.auto)
    syncSettings(answer.settings_updated_at)
    alerts.sync(answer.alerts_updated_at)
    const { running, latest } = answer
    const told = latest?.id && latest.alert ? { id: latest.id, alert: latest.alert } : null
    // A look that hasn't heard how the latest run's alert went keeps what the run's report said.
    const kept = (was: typeof latestAlert) => (told ? JSON.stringify(was) === JSON.stringify(told) : !!was && was.id === latest?.id)
    setLatestAlert((was) => (kept(was) ? was : told))
    const g = goingRef.current
    if (g && !(g.lost && seq > g.lost.since)) return
    setRefused(null) // whatever refused this page's Run has gone, or is about to be watched

    if (g?.run) {
      // Its stream dropped: still going (watch it again), recorded (shown below as news), or stopped by the server.
      if (running && same(running, g.run)) {
        if (!g.lost!.over) attach(running, g.own) // else it's winding up: the next look will say how it ended
        return
      }
      begin(null)
      if (g.own && !(latest && same(latest, g.run))) {
        shown.current = g.run
        setOpened(true)
        show(g.run, { error: STOPPED })
      }
    }

    if (shown.current === undefined) {
      // Opening: the latest run is old news, shown without a notification.
      shown.current = latest
      if (latest) void showLatest(true).finally(() => setOpened(true))
      else setOpened(true)
    }
    const isNew = (r: RunRef) => !shown.current || after(r, shown.current)
    if (running && isNew(running)) attach(running, false)
    else if (latest && isNew(latest)) {
      shown.current = latest
      void showLatest(false)
    }
  }
  useEffect(() => {
    onStatus.current = handleStatus
  })

  useEffect(() => () => watching.current?.abort(), []) // leaving stops watching; the run goes on

  // The platforms whose promo-leg picker needs a board before a run: every run fetches its own otherwise. PrizePicks' is
  // ready from the start; the others' feeds run to megabytes, so they're asked only once promo legs are wanted.
  const picking = settings && options?.platforms
    .filter((p) => p.promos && settings.platforms.includes(p.id) && (p.id === 'prizepicks' || promos[p.id]?.kind === 'legs'))
    .map((p) => p.id).join()
  useEffect(() => {
    if (picking === undefined || picking === null) return
    // StrictMode mounts twice in dev: results from the discarded mount are dropped, so only the kept one fetches a
    // board (back-to-back fetches get rate-limited by the partner feed).
    let live = true
    const fetchNow = async (platform: string) => {
      setFetching(platform)
      try {
        const fresh = await fetchBoard(platform)
        if (!live) return
        setBoards((all) => ({ ...all, [platform]: fresh }))
        setFetchErrors(({ [platform]: _, ...others }) => others)
      } catch (e) {
        if (live) setFetchErrors((all) => ({ ...all, [platform]: message(e) }))
      }
    }
    getBoards()
      .catch((): Boards => ({}))
      .then(async (saved) => {
        if (!live) return
        setBoards(saved)
        for (const platform of picking.split(',').filter(Boolean)) {
          const board = saved[platform]
          if (live && (!board || minutesSince(board.saved_at) > STALE_MINUTES)) await fetchNow(platform)
        }
        if (live) setFetching(null)
      })
    return () => {
      live = false
    }
  }, [picking])

  const asked = settings ? toRun(settings, noCache, Object.fromEntries((options?.platforms ?? []).filter((p) => p.promos).map((p) => [p.id, promos[p.id] ?? NO_PROMOTION]))) : null
  const problem = asked && isProblem(asked) ? asked : null
  const request = asked && !isProblem(asked) ? asked : null
  const held = going && !going.own && going.run ? heldFor(going.run) : null
  // A run fetches the board too; starting one mid-fetch would hit the partner feed right behind this one (HTTP 429).
  const nameOf = (id: string) => options?.platforms.find((p) => p.id === id)?.name ?? id
  const blocked = (problem && (problem.platform ? `${nameOf(problem.platform)}: ${problem.text}` : problem.text)) ?? held ?? (fetching ? 'Fetching the board…' : null) ?? refused
  const heldNote = !going?.own && blocked ? blocked : null

  const upload = async (platform: string, file: File) => {
    setUploading(true)
    setError(null)
    setFailure(null)
    try {
      const board = await putBoard(platform, file)
      setBoards((all) => ({ ...all, [platform]: board }))
      if (hash !== platform) namePlatform(platform) // stay on it: with its old result gone, another would be the best
      setFetchErrors((all) => Object.fromEntries(Object.entries(all).filter(([p]) => p !== platform))) // the upload is the fallback for it
      // Its part of a report from the old board no longer matches, and its promo legs were picked from that board.
      setReport((was) => {
        const kept = was?.report.platforms.filter((p) => p.id !== platform) ?? []
        return was && kept.length ? { ...was, report: { ...was.report, platforms: kept } } : null
      })
      setPromos((all) => (all[platform] ? { ...all, [platform]: { ...all[platform], legs: [] } } : all))
    } catch (e) {
      setError(message(e))
    } finally {
      setUploading(false)
    }
  }

  const run = async () => {
    if (!request || fetching || goingRef.current) return
    let named: RunHead | null = null // the server names the run as it starts it
    begin({ own: true, run: null })
    setError(null)
    setFailure(null)
    setRefused(null)
    setFetchErrors({}) // the run fetches again, and its report says if it had to fall back
    setProgress(null)
    const onRun = (h: RunHead) => {
      named = h
      begin({ own: true, run: h })
      setNoCache(false) // fresh odds are for the run asked for, and the server has it now
    }
    try {
      const next = await runReport(request, { onRun, onProgress: (p) => setProgress((prev) => advance(prev, p)), onBoard: (p, b) => setBoards((all) => ({ ...all, [p]: b })) })
      end(named, { report: next })
    } catch (e) {
      if (named && e instanceof RunFailed) end(named, { error: e.message, stopped: e.stopped })
      else if (named) lose(false) // the run may go on without this page
      else {
        // The server never started a run: refused (another got there first: the next look watches it), or the request
        // failed before it could.
        begin(null)
        setOpened(true)
        if (e instanceof ApiError && e.status === 409) setRefused(message(e))
        else {
          setError(message(e))
          notifier.notify({ ok: false, error: message(e) })
        }
        status.look()
      }
    }
  }

  const toggleAuto = () => {
    if (!auto || autoBusy.current) return
    const before = auto
    const enabled = !auto.enabled
    autoBusy.current = true
    setAuto({ ...auto, enabled, next_run_at: null, off_reason: null })
    setAutoError(null)
    putAuto(enabled)
      .then(setAuto)
      .catch((e) => {
        setAuto(before)
        setAutoError(`Couldn't switch auto runs ${enabled ? 'on' : 'off'}: ${message(e)}`)
      })
      .finally(() => {
        autoBusy.current = false
        autoQuietThrough.current = status.asked()
      })
  }

  const autoNote = autoError ?? (auto && !auto.enabled ? auto.off_reason : null)
  /** How the alert of the run shown went, when that run is the latest and the server has said. */
  const alertOf = (id: string | null) => (id !== null && latestAlert?.id === id ? latestAlert.alert : null)
  const failureAlert = failure && alertOf(failure.id)
  // The report shown is no longer the latest word while a run is going, or once a newer run failed: it dims.
  const stale = !!going || !!failure

  // The platforms: a row each, and the open one's promos, board and report. Opens on the best unless the URL names one.
  const rows = options && settings ? overviewRows(report?.report.platforms ?? [], options.platforms, settings.platforms) : []
  const chosen = rows.find((r) => r.id === hash)
  const open = chosen ?? rows[0]
  const openOption = options?.platforms.find((p) => p.id === open?.id)
  const platformsRef = useRef<HTMLDivElement>(null)
  useFollowChoice(platformsRef, chosen?.id ?? null)

  return (
    <main className="shell">
      <header className="top">
        <div className="brand">
          <SlipMark />
          <div>
            <h1>Lineup EV Optimizer</h1>
            <p className="engine" data-state={status.engine} role="status">
              {ENGINE_LABEL[status.engine]}
            </p>
          </div>
        </div>
      </header>

      {/* The setup, read before Run: what it runs, and where its alerts go. */}
      {options && settings ? (
        <SettingsPanel
          options={options}
          settings={settings}
          onChange={change}
          saveError={saveError}
          savedAt={savedAt}
          problem={problem}
        />
      ) : (
        !loadError && <SettingsPlaceholder />
      )}
      <AlertsPanel alerts={alerts} />

      {/* The Run row, after the setup and above the report. On a phone its bar (Run and the auto runs switch) holds to
          the foot of the screen; the rest of the row stays here in the page. */}
      <div className="run-row">
        <div className="run-bar">
          <button
            type="button"
            className="primary run-button"
            disabled={!request || !!blocked || !!going || uploading}
            aria-busy={going?.own || undefined}
            aria-describedby={heldNote ? 'run-held' : undefined}
            onClick={run}
          >
            {going?.own ? runningLabel(progress) : 'Run'}
          </button>
          <AutoRunsSwitch auto={auto} onToggle={toggleAuto} />
        </div>
        <div className="run-notes">
          <label className="check fresh">
            <input type="checkbox" checked={noCache} onChange={(e) => setNoCache(e.target.checked)} />
            <span>
              Fresh odds <span className="muted small">(skip the 1-minute cache)</span>
            </span>
          </label>
          {heldNote && (
            <span id="run-held" className="warn">
              {heldNote}
            </span>
          )}
          <NextRun auto={auto} />
        </div>
      </div>
      {autoNote && <p className="warn small auto-note">{autoNote}</p>}

      {going && (
        <RunProgressBar progress={progress} startedAt={going.run?.started_at} reveal={going.own} />
      )}

      {(error ?? loadError) && (
        <div className="error" role="alert">
          <p>{sentence((error ?? loadError)!)}</p>
        </div>
      )}

      {failure && (
        <div className="error" role="alert">
          <p className="run-mark">{failure.label} failed</p>
          <p>{sentence(failure.error)}</p>
          <button type="button" className="link" disabled={!request || !!blocked || !!going || uploading} onClick={run}>
            Try again
          </button>
        </div>
      )}
      {failureAlert && (
        <p className="small alert-line">
          <AlertNote alert={failureAlert} />
        </p>
      )}

      {options && settings && open && (report || going || opened || status.missed) && (
        <div className="platforms" data-chosen={chosen ? '' : undefined} ref={platformsRef}>
          <Overview rows={rows} open={open.id} ran={report && { at: report.at, platforms: report.report.settings.platforms }} stale={stale} busy={!!going}>
            {report && (
              <ReportHead report={report.report} label={runLabel(report.by, report.at, stale)} at={report.at} alert={alertOf(report.id)} />
            )}
          </Overview>

          <section className="detail" aria-labelledby="detail-h">
            <header className="detail-head">
              <button type="button" className="link detail-back" onClick={closePlatform}>
                All platforms
              </button>
              <h2 id="detail-h" tabIndex={-1}>
                {open.name}
              </h2>
              {open.entry?.estimated && open.entry.payout_factor != null && (
                <p className="muted small">
                  Estimated: {open.name} pays winners from a shared pool, so EV counts {+(open.entry.payout_factor * 100).toFixed(1)}% of
                  the payout it shows.
                </p>
              )}
              {open.entry?.promo_note && <p className="muted small">{open.entry.promo_note}</p>}
              {Object.entries(open.entry?.left_out ?? {}).map(([league, why]) => (
                <p key={league} className="muted small">
                  {league} left out: {why}.
                </p>
              ))}
            </header>
            {openOption?.promos && (
              <PromoPanel
                key={open.id}
                platform={openOption}
                promotion={promos[open.id] ?? NO_PROMOTION}
                onChange={(p) => setPromos((all) => ({ ...all, [open.id]: p }))}
                sports={settings.sports}
                hours={positive(settings.hours)}
                boardKey={boards?.[open.id]?.saved_at ?? null}
                problem={problem?.platform === open.id ? problem : null}
              />
            )}
            <BoardPanel
              key={`${open.id}-board`}
              name={open.name}
              board={boards && (boards[open.id] ?? null)}
              fetching={fetching === open.id}
              fetchError={fetchErrors[open.id] ?? null}
              uploading={uploading}
              locked={!!fetching || uploading || !!going}
              appUrl={openOption?.app_url ?? null}
              onFile={(file) => void upload(open.id, file)}
            />
            {open.entry ? (
              <ReportView
                key={report!.id ?? report!.at}
                entry={open.entry}
                stale={stale}
                busy={!!going}
                opened={report!.opened}
                top={count(settings.top) ?? DEFAULT_TOP}
                slipType={settings.slipType}
                slipSize={settings.slipSize}
                onFilter={(f) => change({ ...settings, ...f })}
              />
            ) : (
              !going && (
                <section className="report-empty" aria-label="No report yet">
                  <div className="block">
                    <h3>Best Slips</h3>
                    <p className="empty-box muted">
                      Run builds the best {Object.values(openOption?.slip_names ?? {}).join(' and ')} slip of each size, one leg per game.
                    </p>
                  </div>
                  <div className="block">
                    <h3>Top Legs</h3>
                    <p className="empty-box muted">Every line on the board priced against FanDuel and DraftKings, best first.</p>
                  </div>
                </section>
              )
            )}
          </section>
          {report && <p className="muted small">{report.report.timing.summary}</p>}
        </div>
      )}

      <footer className="foot">
        <span className="muted small" aria-hidden="true">
          Theme
        </span>
        <Segmented<Theme>
          label="Theme"
          value={theme}
          options={[
            { value: 'system', label: 'System' },
            { value: 'light', label: 'Light' },
            { value: 'dark', label: 'Dark' },
          ]}
          onPick={setTheme}
        />
      </footer>

      <RunToast notice={notifier.notice} onClose={notifier.dismiss} onHold={notifier.hold} />
    </main>
  )
}

export default App
