import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { PlatformReport, Report } from './api'
import App from './App'
import { bothReport, entry, fakeServer, options, routes, savedBoards, sleeperEntry } from './test/fixtures'

// Sprint 14: a run over several platforms opens on an overview, a row each, best EV first; a platform's promos, board
// and report open below it, and which one is open is in the URL.

let server: ReturnType<typeof fakeServer>

function stub(answer: Report = bothReport, table: Parameters<typeof routes>[0] = {}) {
  const fn = vi.fn(
    routes({
      ...server.routes,
      'GET /api/options': () => Response.json(options),
      'GET /api/boards': () => savedBoards({ saved_at: new Date().toISOString(), projections: 11, source: 'fetched' }),
      'POST /api/run': () => Response.json(answer),
      ...table,
    }),
  )
  vi.stubGlobal('fetch', fn)
  return fn
}

const goTo = async (hash: string) => {
  await act(async () => {
    history.replaceState(null, '', hash || location.pathname)
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  })
}

beforeEach(() => {
  server = fakeServer()
  server.state.settings = { ...options.defaults, platforms: ['prizepicks', 'sleeper'], saved: true, updated_at: null }
})

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
  history.replaceState(null, '', location.pathname)
})

const overview = () => screen.getByRole('region', { name: 'Overview' })
const rows = () => within(overview()).getAllByRole('link')
const detail = (name: string) => screen.getByRole('region', { name })
const fetchedNow = () => ({ saved_at: new Date().toISOString(), projections: 11, source: 'fetched' as const })
const platforms = (over: Partial<PlatformReport>[]): Report => ({
  ...bothReport,
  platforms: [
    { ...entry, board: fetchedNow(), ...over[0] },
    { ...sleeperEntry, board: fetchedNow(), ...over[1] },
  ],
})

async function ran(answer?: Report, table?: Parameters<typeof routes>[0]) {
  const fetched = stub(answer, table)
  render(<App />)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled())
  await userEvent.click(screen.getByRole('button', { name: 'Run' }))
  await screen.findByText(/^Run took/)
  return fetched
}

describe('Overview rows', () => {
  it("puts the best EV first, each with its platform's best slip as that platform names it", async () => {
    await ran()
    expect(rows()[0]).toHaveTextContent(/^Sleeper.*Max 2.*\+\$2\.50.*\+25\.0%/)
    expect(rows()[1]).toHaveTextContent(/^PrizePicks.*Power 2.*\+\$1\.23.*\+12\.3%/)
    expect(rows()[0]).toHaveAttribute('data-best')
    expect(rows()[1]).not.toHaveAttribute('data-best')
  })

  it('puts a platform with nothing to play last, saying why in words', async () => {
    await ran(platforms([{ status: 'failed', reason: "couldn't fetch the board from PrizePicks' partner feed: HTTP 503", slips: [], legs: [], ref_slip: null, board: null }, {}]))
    expect(rows()[1]).toHaveTextContent(/^PrizePicks.*Couldn't fetch the board from PrizePicks' partner feed: HTTP 503/)
    expect(rows()[1]).not.toHaveTextContent('$')
    await goTo('#prizepicks')
    expect(within(detail('PrizePicks')).queryByRole('region', { name: 'Top Legs' })).not.toBeInTheDocument()
  })

  it('says in the detail what an estimate counts on', async () => {
    await ran(platforms([{ estimated: true, payout_factor: 0.95 }, {}]))
    await goTo('#prizepicks')
    expect(detail('PrizePicks')).toHaveTextContent('Estimated: PrizePicks pays winners from a shared pool, so EV counts 95% of the payout it shows.')
    await goTo('#sleeper')
    expect(detail('Sleeper')).not.toHaveTextContent('Estimated')
  })

  it("gives an estimated platform's bar as a pick's that pays 1x", async () => {
    await ran(platforms([{}, { estimated: true, payout_factor: 0.95, ref_slip: { type: 'flex', name: 'Flex', size: 6, break_even: 0.5437 } }]))
    await goTo('#sleeper')
    expect(detail('Sleeper')).toHaveTextContent('clear the Flex 6 break-even: 54.4% at 1x')
  })

  const plainSlip = { ...entry.slips[0], legs: entry.slips[0].legs.map((l) => ({ ...l, promo_type: '' })) }

  it("says on its row to check a payout that looks too good, and counts one leg as one", async () => {
    await ran(platforms([{ slips: [{ ...plainSlip, ev_pct: 0.4 }] }, { legs: sleeperEntry.legs.slice(0, 1) }]))
    expect(rows()[0]).toHaveTextContent(/check the payout$/)
    expect(rows()[1]).toHaveTextContent(/1 leg priced$/)
  })

  it('leaves a promo leg entered by hand off a row whose best slip does without it', async () => {
    await ran(platforms([{ promo: 'promo leg', slips: [plainSlip] }, {}]))
    expect(within(overview()).queryByText('promo leg')).not.toBeInTheDocument()
  })

  it('marks an estimated platform, and a promo its EV counts on', async () => {
    await ran(platforms([{ promo: 'bonus' }, { estimated: true }]))
    expect(within(rows()[0]).getByText('Estimated')).toBeInTheDocument()
    expect(within(rows()[1]).getByText('bonus')).toBeInTheDocument()
  })

  it("names the promo pick in a platform's best slip", async () => {
    const [slip] = entry.slips
    await ran(platforms([{ slips: [{ ...slip, legs: [{ ...slip.legs[0], promo_type: 'taco' }, ...slip.legs.slice(1)] }] }, {}]))
    expect(within(rows().find((r) => /^PrizePicks/.test(r.textContent!))!).getByText('taco')).toBeInTheDocument()
  })

  it('says beside the result when the rule it was priced by is not confirmed', async () => {
    const promo_note = 'Rule not confirmed: the boost is taken to raise the profit, not the stake.'
    await ran(platforms([{}, { promo: 'boost 1.25x', promo_note }]))
    await goTo('#sleeper')
    expect(within(detail('Sleeper')).getByText(promo_note)).toBeInTheDocument()
  })

  it('counts what was priced, and says when the board was an uploaded one', async () => {
    await ran(platforms([{ board: { saved_at: new Date().toISOString(), projections: 11, source: 'uploaded' } }, {}]))
    expect(rows()[0]).toHaveTextContent(/2 legs priced$/)
    expect(rows()[1]).toHaveTextContent(/2 legs priced · board uploaded just now$/)
  })

  it("says how old a platform's board is when it was already old when the run began", async () => {
    const saved_at = new Date(Date.now() - 5 * 3600_000).toISOString()
    await ran(platforms([{}, { board: { saved_at, projections: 11, source: 'fetched' } }]))
    expect(within(rows()[0]).getByText('board fetched 5 h ago')).toHaveClass('warn')
    expect(rows()[1]).not.toHaveTextContent(/board/)
  })

  it('lists the platforms a run will price before the first one', async () => {
    stub()
    render(<App />)
    expect(await screen.findByRole('region', { name: 'Overview' })).toBeInTheDocument()
    expect(rows().map((r) => r.textContent)).toEqual([expect.stringMatching(/^PrizePicks.*No run yet/), expect.stringMatching(/^Sleeper.*No run yet/)])
  })

  it('says a platform picked since was not in the run', async () => {
    await ran({ ...bothReport, settings: { ...bothReport.settings, platforms: ['prizepicks'] }, platforms: [entry] })
    expect(rows()[1]).toHaveTextContent(/^Sleeper.*Not in this run/)
  })
})

describe('The open platform', () => {
  it('is the best one until another is chosen, which the URL then names', async () => {
    await ran()
    expect(rows()[0]).toHaveAttribute('aria-current', 'true')
    expect(within(detail('Sleeper')).getByRole('heading', { name: 'Max 2' })).toBeInTheDocument()
    expect(rows()[1]).toHaveAttribute('href', '#prizepicks')

    await userEvent.click(rows()[1])
    expect(await screen.findByRole('region', { name: 'PrizePicks' })).toBeInTheDocument()
    expect(location.hash).toBe('#prizepicks')
    expect(rows()[1]).toHaveAttribute('aria-current', 'true')
    expect(rows()[0]).toHaveTextContent(/^Sleeper/) // choosing never re-sorts
    expect(screen.queryByRole('region', { name: 'Sleeper' })).not.toBeInTheDocument()
  })

  it('stays the chosen one after another run', async () => {
    history.replaceState(null, '', '#prizepicks')
    await ran()
    expect(detail('PrizePicks')).toBeInTheDocument()
    expect(document.querySelector('.platforms')).toHaveAttribute('data-chosen')
  })

  it('goes back to the overview', async () => {
    await ran()
    await userEvent.click(rows()[1])
    await userEvent.click(await screen.findByRole('button', { name: 'All platforms' }))
    await waitFor(() => expect(document.querySelector('.platforms')).not.toHaveAttribute('data-chosen'))
    expect(location.hash).toBe('')
  })

  it('stays on a platform whose board was just uploaded, though its old result is gone', async () => {
    stub(platforms([{ slips: [{ ...entry.slips[0], ev: 9, ev_pct: 0.9 }] }, {}]), {
      'PUT /api/boards/prizepicks': () => Response.json({ saved_at: new Date().toISOString(), projections: 12, source: 'uploaded' }),
    })
    render(<App />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled())
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    await screen.findByText(/^Run took/)
    await userEvent.upload(within(detail('PrizePicks')).getByLabelText('Choose board file'), new File(['{}'], 'b.json', { type: 'application/json' }))
    expect(await screen.findByText('Uploaded just now')).toBeInTheDocument()
    expect(detail('PrizePicks')).toBeInTheDocument()
    expect(rows().map((r) => r.textContent)).toEqual([expect.stringMatching(/^Sleeper/), expect.stringMatching(/^PrizePicks.*New board: run again/)])
  })

  it('opens as usual on a hash that cannot be read', async () => {
    history.replaceState(null, '', '#%')
    await ran()
    expect(detail('Sleeper')).toBeInTheDocument()
  })

  it('ignores a platform the URL names that is not on the page', async () => {
    history.replaceState(null, '', '#dabble')
    await ran()
    expect(detail('Sleeper')).toBeInTheDocument()
  })

  it('holds its own promos and board, and only a board that can be uploaded says so', async () => {
    await ran()
    const sleeper = within(detail('Sleeper'))
    expect(sleeper.getByRole('region', { name: 'Board' })).toBeInTheDocument()
    expect(sleeper.getByRole('region', { name: 'Promos' })).toBeInTheDocument()
    expect(sleeper.queryByText(/upload/i)).not.toBeInTheDocument()
    await userEvent.click(rows()[1])
    const pp = within(await screen.findByRole('region', { name: 'PrizePicks' }))
    expect(pp.getByRole('region', { name: 'Promos' })).toBeInTheDocument()
    expect(pp.getByText('Upload a board instead')).toBeInTheDocument()
  })

  it('names the leagues it was not read for, and why', async () => {
    await ran()
    expect(within(detail('Sleeper')).getByText(/^NFL left out: its public NFL feed doesn't match the app/)).toBeInTheDocument()
  })
})

describe('A platform that pays each pick its own multiplier', () => {
  it('shows what each pick pays, in the table and the slips', async () => {
    await ran()
    const legs = within(detail('Sleeper')).getByRole('region', { name: 'Top Legs' })
    expect(within(legs).getByRole('columnheader', { name: 'Pays' })).toBeInTheDocument()
    expect(within(legs).getByRole('cell', { name: '2.30x' })).toBeInTheDocument()
    expect(within(legs).getByText('1 of 2 legs clear the Flex 5 break-even: prob × pays of 0.963')).toBeInTheDocument()
    expect(within(within(detail('Sleeper')).getByRole('region', { name: 'Best Slips' })).getAllByText('2.30x')).toHaveLength(2)
    await goTo('#prizepicks')
    expect(screen.queryByRole('columnheader', { name: 'Pays' })).not.toBeInTheDocument()
  })

  it('filters slips by the names it uses', async () => {
    await ran()
    const type = within(detail('Sleeper')).getByRole('group', { name: 'Slip type' })
    expect(within(type).getAllByRole('button').map((b) => b.textContent)).toEqual(['All', 'Max', 'Flex'])
  })
})

describe('Edge against', () => {
  const slips = () => within(screen.getByLabelText('Edge against')).getAllByRole('option').map((o) => o.textContent)

  it('offers the slips the chosen platforms have, each by the names of those that have it', async () => {
    server.state.settings.ref_slip = 'power7'
    stub()
    render(<App />)
    const group = await screen.findByRole('group', { name: 'Platforms' })
    expect(slips()).toContain('Power 3 / Max 3')
    expect(slips()).toContain('Max 7')
    expect(screen.getByLabelText('Edge against')).toHaveDisplayValue('Max 7')
    await userEvent.click(within(group).getByRole('button', { name: 'Sleeper' }))
    expect(slips()).not.toContain('Power 7')
    expect(screen.getByLabelText('Edge against')).toHaveDisplayValue('Lowest break-even (auto)')
  })
})

describe('The board fetched on opening', () => {
  const fetches = (fetched: ReturnType<typeof stub>) => fetched.mock.calls.filter(([url]) => url === '/api/boards/prizepicks/fetch').length

  it("is left alone, holding nothing, while PrizePicks isn't chosen, and fetched once it is", async () => {
    server.state.settings.platforms = ['sleeper']
    const fetched = stub(bothReport, {
      'GET /api/boards': () => savedBoards(null),
      'POST /api/boards/prizepicks/fetch': () => Response.json({ saved_at: new Date().toISOString(), projections: 12, source: 'fetched' }),
    })
    render(<App />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled())
    expect(fetches(fetched)).toBe(0)
    await userEvent.click(within(screen.getByRole('group', { name: 'Platforms' })).getByRole('button', { name: 'PrizePicks' }))
    await waitFor(() => expect(fetches(fetched)).toBe(1))
    await userEvent.click(within(screen.getByRole('group', { name: 'Leagues' })).getByRole('button', { name: 'MLB' }))
    expect(fetches(fetched)).toBe(1)
  })
})

describe('Platform chips', () => {
  it('are run settings: saved, sent with the run, and at least one is needed', async () => {
    const fetched = stub()
    render(<App />)
    const group = await screen.findByRole('group', { name: 'Platforms' })
    await userEvent.click(within(group).getByRole('button', { name: 'Sleeper' }))
    await waitFor(() => expect(server.state.settings.platforms).toEqual(['prizepicks']))
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    await screen.findByText(/^Run took/)
    const call = fetched.mock.calls.find(([url]) => url === '/api/run')!
    expect(JSON.parse(String(call[1]!.body)).platforms).toEqual(['prizepicks'])

    await userEvent.click(within(group).getByRole('button', { name: 'PrizePicks' }))
    expect(screen.getAllByText('Pick at least one platform.')).toHaveLength(2)
    expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled()
  })
})

describe('A promo per platform', () => {
  const promoKind = (platform: string) => within(within(detail(platform)).getByRole('group', { name: 'Promo kind' }))
  const sent = (fetchMock: ReturnType<typeof stub>) =>
    JSON.parse(String(fetchMock.mock.calls.filter(([url]) => url === '/api/run').at(-1)![1]!.body)).promos
  const rerun = async (fetchMock: ReturnType<typeof stub>) => {
    const before = fetchMock.mock.calls.filter(([url]) => url === '/api/run').length
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) => url === '/api/run')).toHaveLength(before + 1))
  }

  it('sends a different one for each', async () => {
    const fetchMock = await ran()
    await userEvent.click(promoKind('Sleeper').getByRole('button', { name: 'Boost' }))
    await userEvent.clear(screen.getByLabelText(/boost ×/i))
    await userEvent.type(screen.getByLabelText(/boost ×/i), '1.25')
    await goTo('#prizepicks')
    await userEvent.click(promoKind('PrizePicks').getByRole('button', { name: 'Bonus entry' }))
    await rerun(fetchMock)
    expect(sent(fetchMock)).toMatchObject({ sleeper: { bonus: false, boost: 1.25 }, prizepicks: { bonus: true, boost: null } })
  })

  it('speaks of the platform it is on', async () => {
    await ran()
    expect(within(detail('Sleeper')).getByText('(e.g. free picks)')).toBeInTheDocument()
    await userEvent.click(promoKind('Sleeper').getByRole('button', { name: 'Boost' }))
    expect(within(detail('Sleeper')).getByText(/^Rule not confirmed/)).toBeInTheDocument()
    await userEvent.click(promoKind('Sleeper').getByRole('button', { name: 'Bonus entry' }))
    expect(within(detail('Sleeper')).getByText(/Max slips only/)).toBeInTheDocument()
  })

  it('fetches a board to pick promo legs from only once they are wanted, and takes the multiplier', async () => {
    const line = { sport: 'NBA', matchup: 'DET vs ATL', player: 'Dee Troit', stat_label: 'Points', line: 16.5, multipliers: { over: 2.3 } }
    const fetchMock = await ran(undefined, {
      'POST /api/boards/sleeper/fetch': () => Response.json({ saved_at: new Date().toISOString(), projections: 4, source: 'fetched' }),
      'GET /api/boards/sleeper/lines?sports=NFL%2CNBA%2CNHL%2CMLB&hours=24': () => Response.json([line]),
    })
    const fetches = () => fetchMock.mock.calls.filter(([url]) => url === '/api/boards/sleeper/fetch').length
    expect(fetches()).toBe(0)
    await userEvent.click(promoKind('Sleeper').getByRole('button', { name: 'Promo legs' }))
    await userEvent.type(await screen.findByLabelText('Find a line on the board'), 'troit')
    expect(fetches()).toBe(1)
    await userEvent.click(await screen.findByRole('button', { name: /Dee Troit/ }))
    const pays = screen.getByLabelText('Pays ×')
    expect(pays).toHaveValue(2.3)
    await userEvent.clear(pays)
    await userEvent.click(screen.getByRole('button', { name: 'Add promo leg' }))
    expect(screen.getByText(/multiplier/i)).toBeInTheDocument()
    await userEvent.type(pays, '1.78')
    await userEvent.click(screen.getByRole('button', { name: 'Add promo leg' }))
    expect(screen.getByRole('list', { name: 'Promo legs' })).toHaveTextContent('Dee Troit · Over 16.5 Points · 1.78x')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled())
    await rerun(fetchMock)
    const { multipliers: _, ...picked } = line
    expect(sent(fetchMock).sleeper.promo_legs).toEqual([{ ...picked, side: 'over', multiplier: 1.78 }])
  })
})

describe('A platform whose board could not be fetched for promo legs', () => {
  it('drops the error once a later fetch works', async () => {
    let up = false
    await ran(undefined, {
      'POST /api/boards/sleeper/fetch': () =>
        up
          ? Response.json({ saved_at: new Date().toISOString(), projections: 4, source: 'fetched' })
          : Response.json({ detail: 'feed down' }, { status: 502 }),
      'GET /api/boards/sleeper/lines?sports=NFL%2CNBA%2CNHL%2CMLB&hours=24': () => Response.json([]),
    })
    const kind = within(within(detail('Sleeper')).getByRole('group', { name: 'Promo kind' }))
    await userEvent.click(kind.getByRole('button', { name: 'Promo legs' }))
    expect(await screen.findByText(/feed down/i)).toBeInTheDocument()
    up = true
    await userEvent.click(kind.getByRole('button', { name: 'None' }))
    await userEvent.click(kind.getByRole('button', { name: 'Promo legs' }))
    await waitFor(() => expect(screen.queryByText(/feed down/i)).not.toBeInTheDocument())
  })
})
