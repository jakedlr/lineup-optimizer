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
const platforms = (over: Partial<PlatformReport>[]): Report => ({
  ...bothReport,
  platforms: [
    { ...entry, ...over[0] },
    { ...sleeperEntry, ...over[1] },
  ],
})

async function ran(answer?: Report) {
  const fetched = stub(answer)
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

  it('marks an estimated platform, and a promo its EV counts on', async () => {
    await ran(platforms([{ promo: 'bonus' }, { estimated: true }]))
    expect(within(rows()[0]).getByText('Estimated')).toBeInTheDocument()
    expect(within(rows()[1]).getByText('bonus')).toBeInTheDocument()
  })

  it('counts what was priced, and says when the board was an uploaded one', async () => {
    await ran(platforms([{ board: { saved_at: new Date().toISOString(), projections: 11, source: 'uploaded' } }, {}]))
    expect(rows()[0]).toHaveTextContent(/2 legs priced$/)
    expect(rows()[1]).toHaveTextContent(/2 legs priced · board uploaded just now$/)
  })

  it('lists the platforms a run will price before the first one', async () => {
    stub()
    render(<App />)
    expect(await screen.findByRole('region', { name: 'Overview' })).toBeInTheDocument()
    expect(rows().map((r) => r.textContent)).toEqual([expect.stringMatching(/^PrizePicks.*No run yet/), expect.stringMatching(/^Sleeper.*No run yet/)])
  })

  it('says a platform picked since was not in the run', async () => {
    await ran({ ...bothReport, platforms: [entry] })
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
    expect(rows().map((r) => r.textContent)).toEqual([expect.stringMatching(/^Sleeper/), expect.stringMatching(/^PrizePicks.*Not in this run/)])
  })

  it('ignores a platform the URL names that is not on the page', async () => {
    history.replaceState(null, '', '#dabble')
    await ran()
    expect(detail('Sleeper')).toBeInTheDocument()
  })

  it('holds its own promos and board: Sleeper has no promos, and no board to upload', async () => {
    await ran()
    const sleeper = within(detail('Sleeper'))
    expect(sleeper.getByRole('region', { name: 'Board' })).toBeInTheDocument()
    expect(sleeper.queryByRole('region', { name: 'Promos' })).not.toBeInTheDocument()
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
