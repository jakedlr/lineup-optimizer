import { SLEEPER_FEED, sleeperBoard, UNDERDOG_FEED, underdogBoard, writeFeed } from './board.ts'
import { expect, run, test } from './test.ts'

// Sprint 15: Underdog guarantees no payout, so its row and its detail both say its EV is an estimate, in words.

test.beforeEach(async ({ request }) => {
  writeFeed()
  writeFeed(SLEEPER_FEED, sleeperBoard)
  writeFeed(UNDERDOG_FEED, underdogBoard)
  const data = { platforms: ['prizepicks', 'sleeper', 'underdog'] }
  expect((await request.patch('/api/settings', { data })).ok()).toBe(true)
})

for (const [width, height] of [[1440, 900], [700, 900], [390, 844], [320, 700]]) {
  test(`three platforms fit at ${width} wide, and Underdog is marked estimated`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await run(page)
    const rows = page.getByRole('region', { name: 'Overview' }).getByRole('link')
    await expect(rows).toHaveCount(3)
    const underdog = rows.filter({ hasText: 'Underdog' })
    await expect(underdog.getByText('Estimated')).toBeVisible()
    await expect(page.getByText('Estimated', { exact: true })).toHaveCount(1)
    for (const row of await rows.all()) expect((await row.boundingBox())!.height).toBeLessThan(110)
    const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    expect(await fits()).toBe(true)

    await underdog.click()
    const detail = page.getByRole('region', { name: 'Underdog', exact: true })
    await expect(detail).toContainText('Estimated: Underdog pays winners from a shared pool, so EV counts 95% of the payout it shows.')
    await expect(detail.getByRole('heading', { name: 'Standard 3' })).toBeVisible()
    await expect(detail.getByRole('row').filter({ hasText: 'Joel Embiid' })).toContainText('1.06x')
    expect(await fits()).toBe(true)
  })
}

test('the pill keeps its shape on the open row', async ({ page }) => {
  await page.goto('/')
  await run(page)
  const row = page.getByRole('region', { name: 'Overview' }).getByRole('link').filter({ hasText: 'Underdog' })
  await row.click()
  await expect(row).toHaveAttribute('aria-current', 'true')
  const colour = (l: typeof row) => l.evaluate((e) => getComputedStyle(e).backgroundColor)
  expect(await colour(row.getByText('Estimated'))).not.toBe(await colour(row))
})
