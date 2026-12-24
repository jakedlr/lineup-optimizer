import { execFileSync } from 'node:child_process'
import { constants, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { open, type FileHandle } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const FIXTURE = new URL('../../tests/fixtures/pp_projections.json', import.meta.url)
// Mounted into the e2e container as its platforms' feeds, one <platform>.json each (docker-compose.e2e.yml,
// PPOPT_BOARD_DIR).
const FEED_DIR = new URL('./.feed/', import.meta.url)
const FEED = new URL('prizepicks.json', FEED_DIR)

/** The fixture board with every game moved to two hours from now, so it falls inside the run window. */
export function freshBoard(): Buffer {
  const board = JSON.parse(readFileSync(FIXTURE, 'utf8'))
  const start = new Date(Date.now() + 2 * 3600_000).toISOString()
  for (const p of board.data) p.attributes.start_time = p.attributes.end_time = start
  return Buffer.from(JSON.stringify(board))
}

/**
 * A Sleeper board of three NBA games two hours from now: Embiid, Cunningham and Tatum, whom the canned odds price, and
 * a double-double, which nothing does. Each side pays its own multiplier.
 */
export function sleeperBoard(): Buffer {
  const start_time = Date.now() + 2 * 3600_000
  const market = (id: string, game_id: string, wager_type: string, value: number, over: string, under?: string) => ({
    sport: 'nba',
    subject_id: id,
    game_id,
    wager_type,
    status: 'active',
    options: Object.entries({ over, under }).flatMap(([outcome, payout_multiplier]) =>
      payout_multiplier
        ? [{ outcome, payout_multiplier, outcome_value: value, status: 'active', game_status: 'pre_game', line_type: 'normal' }]
        : [],
    ),
  })
  const game = (...teams: string[]) => ({ status: 'pre_game', start_time, teams })
  return Buffer.from(
    JSON.stringify({
      lines: [
        market('1', 'g1', 'pts_reb_ast', 35.5, '2.05', '1.62'),
        market('2', 'g2', 'points', 24.5, '1.78', '1.78'),
        market('3', 'g3', 'points', 27.5, '1.72', '1.86'),
        market('2', 'g2', 'double_double', 0.5, '3.10'),
      ],
      games: { g1: game('CLE', 'PHI'), g2: game('DET', 'ATL'), g3: game('BOS', 'NYK') },
      players: { nba: { 1: 'Joel Embiid', 2: 'Cade Cunningham', 3: 'Jayson Tatum' } },
    }),
  )
}

/** An Underdog board of the same three games, as the app saves one: modifiers on a base payout, not multipliers. */
export function underdogBoard(): Buffer {
  const start = new Date(Date.now() + 2 * 3600_000).toISOString()
  const line = (game: string, player: string, stat: string, stat_name: string, value: string, over: string, under?: string) => ({
    league: 'NBA', game, player, stat, stat_name, value, status: 'active', live: false, promo: false,
    options: Object.entries({ over, under }).flatMap(([side, modifier]) => (modifier ? [{ side, modifier, status: 'active' }] : [])),
  })
  const game = (teams: string) => ({ teams, start, status: 'scheduled' })
  return Buffer.from(
    JSON.stringify({
      platform: 'underdog',
      lines: [
        line('1', 'Joel Embiid', 'pts_rebs_asts', 'Pts + Rebs + Asts', '35.5', '1.06', '0.9'),
        line('2', 'Cade Cunningham', 'points', 'Points', '24.5', '1.0', '1.0'),
        line('3', 'Jayson Tatum', 'points', 'Points', '27.5', '0.91', '1.05'),
        line('2', 'Cade Cunningham', 'double_doubles', 'Double Doubles', '0.5', '1.9'),
      ],
      games: {
        1: game('Cleveland Cavaliers @ Philadelphia 76ers'),
        2: game('Detroit Pistons @ Atlanta Hawks'),
        3: game('Boston Celtics @ New York Knicks'),
      },
    }),
  )
}

/** The Sleeper board with a promo from its feed: Tatum's points at 0.5, a free pick. */
export function sleeperBoardWithFreePick(): Buffer {
  const board = JSON.parse(sleeperBoard().toString())
  const [points] = board.lines.filter((m: { subject_id: string }) => m.subject_id === '3')
  const options = points.options.map((o: object) => ({
    ...o, line_type: 'line_promotion', promotion_type: 'line_discount', outcome_value: 0.5, payout_multiplier: '1.78',
  }))
  return Buffer.from(JSON.stringify({ ...board, promos: [{ ...points, options }] }))
}

export const UNDERDOG_FEED = new URL('underdog.json', FEED_DIR)
export const SLEEPER_FEED = new URL('sleeper.json', FEED_DIR)

/** The partner feed serves the fresh fixture board. Written aside and renamed, so a fetch never reads half of it. */
export function writeFeed(feed: URL = FEED, board: () => Buffer = freshBoard) {
  mkdirSync(new URL('./', feed), { recursive: true })
  const tmp = new URL(`${feed.pathname.split('/').pop()}.tmp`, feed)
  writeFileSync(tmp, board())
  renameSync(tmp, feed)
}

/** The partner feed is down: every fetch fails. */
export function removeFeed() {
  rmSync(FEED, { force: true })
}

/** Upload a board through the page's fallback. */
export const boardFile = () => ({ name: 'projections.json', mimeType: 'application/json', buffer: freshBoard() })

/** How long release waits on a fetch that has opened the pipe but stopped reading it. */
const DRAIN_MS = 30_000

/**
 * The partner feed hangs: the feed file is a named pipe, so a fetch waits on it until `release()` hands it the fresh
 * board (and puts the plain file back). Lets a spec watch a run that is still going. Always release, even when the
 * spec fails: a run left waiting holds every run after it.
 */
export function holdFeed(feed: URL = FEED, board: () => Buffer = freshBoard): () => Promise<void> {
  mkdirSync(new URL('./', feed), { recursive: true })
  rmSync(feed, { force: true })
  execFileSync('mkfifo', [fileURLToPath(feed)])
  return async () => {
    try {
      // Non-blocking: when nothing is reading the pipe (no fetch got that far), there's nobody to hand the board to.
      const pipe = await open(feed, constants.O_WRONLY | constants.O_NONBLOCK)
      try {
        await drainInto(pipe, board())
      } finally {
        await pipe.close()
      }
    } catch (e) {
      if ((e as NodeJS.ErrnoException).code !== 'ENXIO') throw e
    } finally {
      writeFeed(feed, board)
    }
  }
}

/** Write all of `data` to a non-blocking pipe, waiting whenever it's full (64 KB) for the reader to drain it. */
async function drainInto(pipe: FileHandle, data: Buffer) {
  const deadline = Date.now() + DRAIN_MS
  for (let at = 0; at < data.length; ) {
    try {
      at += (await pipe.write(data, at)).bytesWritten
    } catch (e) {
      if ((e as NodeJS.ErrnoException).code !== 'EAGAIN') throw e
      if (Date.now() > deadline) throw new Error(`the fetch stopped reading the held feed after ${at} bytes`)
      await new Promise((r) => setTimeout(r, 5))
    }
  }
}
