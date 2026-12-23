import type { Page } from '@playwright/test'
import { SLEEPER_FEED, sleeperBoard, writeFeed } from './board.ts'
import { expect, run, test } from './test.ts'

// Sprint 14: a run over PrizePicks and Sleeper opens on an overview, a row each; the open platform's promos, board and
// report sit below it, or on a phone in its place.

test.beforeEach(async ({ request }) => {
  writeFeed()
  writeFeed(SLEEPER_FEED, sleeperBoard)
  expect((await request.patch('/api/settings', { data: { platforms: ['prizepicks', 'sleeper'] } })).ok()).toBe(true)
})

const rows = (page: Page) => page.getByRole('region', { name: 'Overview' }).getByRole('link')
const detail = (page: Page, name: string) => page.getByRole('region', { name, exact: true })
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)

async function ran(page: Page, path = '/') {
  await page.goto(path)
  await run(page)
  await expect(rows(page).filter({ hasText: 'legs priced' })).toHaveCount(2)
}

test.describe('on a desktop', () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test('the best platform is open, another opens below the same rows, and the back button returns', async ({ page }) => {
    await ran(page)
    const names = await rows(page).locator('.o-name').allTextContents()
    expect([...names].sort()).toEqual(['PrizePicks', 'Sleeper'])
    const [best, other] = names
    await expect(detail(page, best)).toBeVisible()
    await expect(rows(page).first()).toHaveAttribute('aria-current', 'true')

    await rows(page).nth(1).click()
    await expect(detail(page, other)).toBeVisible()
    await expect(page).toHaveURL(new RegExp(`#${other.toLowerCase()}$`))
    await expect(rows(page).first()).toBeVisible()
    expect(await rows(page).locator('.o-name').allTextContents()).toEqual(names)
    await page.reload()
    await expect(detail(page, other)).toBeVisible()
    await page.goBack()
    await expect(detail(page, best)).toBeVisible()
  })

  test("Sleeper's legs show what each pays", async ({ page }) => {
    await ran(page, '/#sleeper')
    const legs = detail(page, 'Sleeper').getByRole('region', { name: 'Top Legs' })
    await expect(legs.getByRole('columnheader', { name: 'Pays' })).toBeVisible()
    await expect(legs.getByRole('row').filter({ hasText: 'Joel Embiid' })).toContainText('2.05x')
    await expect(detail(page, 'Sleeper').getByRole('heading', { name: 'Max 2' })).toBeVisible()
  })

  test("one platform's board failing leaves the other's result, and its row says why", async ({ page }) => {
    // Stood in for: a board fetched in the last minute is reused, so a missing feed wouldn't fail this run.
    await ran(page)
    const { report } = await (await page.request.get('/api/report/latest')).json()
    const reason = "couldn't fetch the board from Sleeper's public feed: HTTP 503 from https://api.sleeper.app/lines/available?dynamic=true"
    const down = { status: 'failed', reason, board: null, ref_slip: null, legs: [], slips: [], unmatched: {}, unmatched_lines: [] }
    const platforms = report.platforms.map((p: { id: string }) => (p.id === 'sleeper' ? { ...p, ...down } : p))
    await page.route('**/api/run', (route) => route.fulfill({ json: { ...report, platforms } }), { times: 1 })
    await run(page)
    await expect(rows(page).nth(0)).toContainText(/PrizePicks.*legs priced/)
    await expect(rows(page).nth(1)).toContainText(/Sleeper.*Couldn't fetch the board/)
    expect(await fits(page)).toBe(true)
  })
})

for (const width of [700, 1100]) {
  test(`a row stays a line or two at ${width} wide, nothing squeezed or cut`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await ran(page)
    for (const row of await rows(page).all()) {
      expect((await row.boundingBox())!.height).toBeLessThan(80)
      expect((await row.locator('.o-state').boundingBox())!.height).toBeLessThan(24)
    }
    expect(await fits(page)).toBe(true)
  })
}

for (const width of [390, 320]) {
  test.describe(`on a phone ${width} wide`, () => {
    test.use({ viewport: { width, height: 844 }, hasTouch: true, isMobile: true })

    test('a row opens its platform in place of the overview, and Back returns', async ({ page }) => {
      await ran(page)
      await expect(page.locator('.detail')).toBeHidden()
      for (const row of await rows(page).all()) expect((await row.boundingBox())!.height).toBeGreaterThanOrEqual(44)
      expect(await fits(page)).toBe(true)

      const sleeper = rows(page).filter({ hasText: 'Sleeper' })
      await sleeper.tap()
      const heading = page.getByRole('heading', { name: 'Sleeper', exact: true })
      await expect(heading).toBeInViewport()
      await expect(heading).toBeFocused()
      await expect(page.locator('.overview')).toBeHidden()
      expect(await fits(page)).toBe(true)

      await page.getByRole('button', { name: 'All platforms' }).tap()
      await expect(sleeper).toBeInViewport()
      await expect(sleeper).toBeFocused()
      await expect(page.locator('.detail')).toBeHidden()
      expect(new URL(page.url()).hash).toBe('')
    })
  })
}
