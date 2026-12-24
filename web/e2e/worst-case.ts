import type { Page } from '@playwright/test'
import type { Leg, PlatformReport, Report, Slip } from '../src/api.ts'

// The longest and shortest a run can really bring: names from the leagues' rosters, stat labels from stats.json, the
// largest stake the settings take, a feed's error with its whole address, one leg, a thousand legs. Every API call the
// page makes is answered here, so no server's state is read or changed.

const NOW = Date.now()
const minutesAgo = (n: number) => new Date(NOW - n * 60_000).toISOString()

const PLAYERS: [string, string, string, string][] = [
  ['NBA', 'OKC vs SAC', 'Shai Gilgeous-Alexander', 'Pts+Rebs+Asts'],
  ['NFL', 'JAX vs WAS', 'Equanimeous St. Brown', 'Longest Completion'],
  ['MLB', 'NYY vs SD', 'Jo Adell', 'Earned Runs Allowed'],
  ['NBA', 'DEN vs MEM', 'Kentavious Caldwell-Pope', 'Blocked Shots'],
  ['NHL', 'CBJ vs VGK', 'Pierre-Luc Dubois', 'Shots On Goal'],
  ['NBA', 'MIN vs POR', 'Nickeil Alexander-Walker', '3-PT Made'],
  ['NFL', 'SEA vs TB', 'Jaxon Smith-Njigba', 'Receiving Yards'],
  ['NBA', 'LAC vs UTA', 'Bogdan Bogdanović', 'Points'],
]

function leg(n: number, more: Partial<Leg> = {}): Leg {
  const [sport, matchup, player, stat_label] = PLAYERS[n % PLAYERS.length]
  return {
    sport, matchup, stat_label, stat: stat_label, game: `${sport}:${matchup}:${Math.floor(n / PLAYERS.length)}`,
    player, side: n % 2 ? 'under' : 'over', line: n ? 10.5 + n : 1246.5,
    prob: 0.031 + 0.5 / (n + 1), multiplier: n ? 1.06 : 12.35, books: { draftkings: 0.531, ...(n % 3 ? {} : { fanduel: 0.498 }) },
    disagreement: n % 3 ? 0 : 0.033, promo_type: '', modelled: false, edge: 0.412 - n / 20, same_game: n % 2 === 1, ...more,
  }
}

const slip = (type: 'power' | 'flex', name: string, size: number, ev_pct: number, stake: number, legs = Array.from({ length: size }, (_, n) => leg(n))): Slip => ({
  type, name, size, ev: ev_pct * stake, ev_pct, legs,
})

const platform = (id: string, name: string, more: Partial<PlatformReport>): PlatformReport => ({
  id, name, status: 'ok', reason: '', estimated: false, payout_factor: null, board: { saved_at: minutesAgo(1), projections: 28_090, source: 'fetched' },
  promo: null, promo_note: '', left_out: {}, missing: [], ref_slip: { type: 'flex', name: 'Flex', size: 6, break_even: 0.544 },
  legs: [], slips: [], unmatched: {}, unmatched_lines: [], warnings: [], ...more,
})

const ADDRESS = 'https://partner-api.prizepicks.com/projections?per_page=1000&single_stat=true&game_mode=pickem&league_id=7'

export function worstReport(): Report {
  const stake = 10_000
  return {
    settings: { sports: ['NFL', 'NBA', 'NHL', 'MLB'], hours: 168, stake, devig: 'multiplicative', platforms: ['prizepicks', 'sleeper', 'underdog'] },
    platforms: [
      platform('prizepicks', 'PrizePicks', { status: 'failed', reason: `couldn't fetch the board from PrizePicks' partner feed: HTTP 403 from ${ADDRESS}`, board: null, ref_slip: null }),
      platform('sleeper', 'Sleeper', {
        legs: [leg(7, { edge: 0.012 })], unmatched: { 'no exact line': 1 }, board: { saved_at: minutesAgo(60 * 26), projections: 1, source: 'fetched' },
        unmatched_lines: [{ sport: 'NBA', player: 'Shai Gilgeous-Alexander', stat: 'points_and_assists', line: 30.5, reason: 'no exact line' }],
        left_out: { NFL: "its public NFL feed doesn't match the app", MLB: "its lines haven't been checked against the app" },
      }),
      platform('underdog', 'Underdog', {
        estimated: true, payout_factor: 0.95,
        legs: Array.from({ length: 1000 }, (_, n) => leg(n, n === 1 ? { promo_type: 'boosted pick', modelled: true, disagreement: 0.151 } : {})),
        slips: [slip('power', 'Standard', 8, 4.2137, stake), slip('flex', 'Flex', 8, 0.26, stake), slip('power', 'Standard', 2, 0.25, stake), slip('flex', 'Flex', 3, -0.00001, stake),
          slip('power', 'Standard', 3, 0.9, stake, [leg(0), leg(1, { promo_type: 'boosted pick' }), leg(2)])],
        unmatched: { 'unmapped stat': 1965, 'whole-number line': 129 },
        unmatched_lines: Array.from({ length: 2094 }, () => ({ sport: 'NFL', player: 'Equanimeous St. Brown', stat: 'passing_and_rushing_yds', line: 1246.5, reason: 'unmapped stat' })),
        warnings: [`Underdog's NHL lines couldn't be fetched (HTTP 500 from ${ADDRESS})`],
      }),
    ],
    warnings: ['FanDuel: 14 games in the window but no player props posted yet for NFL, NBA, NHL and MLB'],
    live_requests: 1284,
    timing: { seconds: 184.2, books: {}, summary: 'Run took 184.2s: DraftKings 1,284 live requests in 178.8s (rate-limited), FanDuel failed' },
  }
}

const NAMES = { prizepicks: ['Power', 'Flex'], sleeper: ['Max', 'Flex'], underdog: ['Standard', 'Flex'] }

/** Answer everything the page asks of the server from here, with `report` as the latest run's. */
export async function serve(page: Page, report: Report) {
  const run = { id: 'worst', started_by: 'auto', started_at: minutesAgo(1), finished_at: minutesAgo(0) }
  const alert = { sent: false, priority: 4, title: 'HIGH', error: `couldn't reach https://ntfy.sh ([Errno 111] Connection refused)` }
  const settings = { sports: ['NFL', 'NBA', 'NHL', 'MLB'], stake: 10_000, hours: 168, devig: 'multiplicative', ref_slip: null, platforms: Object.keys(NAMES) }
  const saved = { saved: true, updated_at: minutesAgo(60 * 24 * 400) }
  const tier = { enabled: true, edge: 20, legs: 6 }
  const answers: Record<string, unknown> = {
    '/api/health': { status: 'ok' },
    '/api/options': {
      sports: settings.sports, devig: ['worst', 'multiplicative'], ref_slips: ['power2', 'flex6'], defaults: settings,
      platforms: Object.entries(NAMES).map(([id, [power, flex]]) => ({
        id, name: report.platforms.find((p) => p.id === id)!.name, slip_names: { power, flex }, promos: true, promo_kinds: ['bonus', 'boost', 'legs'],
        promo_notes: {}, feed_promos: null, ref_slips: ['power2', 'flex6'], app_url: id === 'prizepicks' ? ADDRESS : null,
      })),
    },
    '/api/settings': { ...settings, ...saved },
    '/api/alerts': { server: 'https://ntfy.sh', topic: 'a-rather-long-topic-name-that-someone-typed-in-by-hand-0123456789', timezone: 'America/Argentina/ComodRivadavia', medium: tier, high: tier, token_set: true, ...saved },
    '/api/boards': Object.fromEntries(report.platforms.map((p) => [p.id, p.board ?? { saved_at: minutesAgo(5), projections: 28_090, source: 'uploaded' }])),
    '/api/status': { auto: { enabled: false, next_run_at: null, off_reason: null }, running: null, latest: { ...run, ok: true, error: null, alert }, settings_updated_at: saved.updated_at, alerts_updated_at: saved.updated_at },
    '/api/report/latest': { ...run, report, alert },
  }
  await page.route('**/api/**', (route) => {
    const answer = answers[new URL(route.request().url()).pathname]
    return answer ? route.fulfill({ json: answer }) : route.fulfill({ status: 404, json: { detail: 'not found' } })
  })
}
