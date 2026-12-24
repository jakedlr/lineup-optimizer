import type { Page } from '@playwright/test'
import { SLEEPER_FEED, sleeperBoard, sleeperBoardWithFreePick, UNDERDOG_FEED, underdogBoard, writeFeed } from './board.ts'
import { expect, run, test } from './test.ts'

// Sprint 16: each platform holds its own promo, for the next run only.

const overview = (page: Page) => page.getByRole('region', { name: 'Overview' })
const open = async (page: Page, name: string) => {
  await overview(page).getByRole('link', { name: new RegExp(`^${name}`) }).click()
  return page.getByRole('region', { name, exact: true })
}

test.beforeEach(async ({ page, request }) => {
  writeFeed(SLEEPER_FEED, sleeperBoard)
  writeFeed(UNDERDOG_FEED, underdogBoard)
  const data = { platforms: ['prizepicks', 'sleeper', 'underdog'] }
  expect((await request.patch('/api/settings', { data })).ok()).toBe(true)
  await page.goto('/')
})

test('a Sleeper boost and an Underdog bonus entry are priced in one run', async ({ page }) => {
  const sleeper = await open(page, 'Sleeper')
  await sleeper.getByRole('button', { name: 'Boost' }).click()
  await sleeper.getByLabel('Boost ×').fill('1.25')
  await expect(sleeper.getByText(/^Rule not confirmed.*Paid as credit/)).toBeVisible()
  const underdog = await open(page, 'Underdog')
  await underdog.getByRole('button', { name: 'Bonus entry' }).click()
  await expect(underdog.getByText(/Standard slips only/)).toBeVisible()
  await run(page)

  await expect(overview(page).getByRole('link', { name: /^Sleeper/ }).getByText('boost 1.25x')).toBeVisible()
  await expect(overview(page).getByRole('link', { name: /^Underdog/ }).getByText('bonus')).toBeVisible()
  await expect(overview(page).getByRole('link', { name: /^PrizePicks/ })).not.toContainText(/boost|bonus/)
  await expect(underdog.getByRole('heading', { name: /^Standard/ }).first()).toBeVisible()
  await expect(underdog.getByRole('region', { name: 'Best Slips' }).getByRole('heading', { name: /^Flex/ })).toHaveCount(0)

  await page.reload() // promos are for the next run only
  await expect((await open(page, 'Sleeper')).getByRole('button', { name: 'None' })).toHaveAttribute('aria-pressed', 'true')
})

test("a free pick in Sleeper's feed is priced as a promo leg and marked in the overview", async ({ page }) => {
  writeFeed(SLEEPER_FEED, sleeperBoardWithFreePick)
  try {
    await page.getByLabel(/Fresh odds/).check() // else a run reuses a board fetched in the last minute
    await run(page)
    await expect(overview(page).getByRole('link', { name: /^Sleeper/ }).getByText('free pick')).toBeVisible()
    const sleeper = await open(page, 'Sleeper')
    await expect(sleeper.getByRole('region', { name: 'Top Legs' }).getByRole('row').filter({ hasText: 'free pick' })).toContainText('Over 0.5 Points')
    await expect(sleeper.getByText(/no size bonus/)).toBeVisible()
  } finally {
    writeFeed(SLEEPER_FEED, sleeperBoard)
  }
})

test('a promo leg on Sleeper takes its multiplier', async ({ page }) => {
  const sleeper = await open(page, 'Sleeper')
  await sleeper.getByRole('button', { name: 'Promo legs' }).click()
  await sleeper.getByLabel('Find a line on the board').fill('tatum')
  await sleeper.getByRole('list', { name: 'Board lines' }).getByRole('button', { name: /Jayson Tatum/ }).first().click()
  await expect(sleeper.getByLabel('Pays ×')).toHaveValue('1.72')
  await sleeper.getByLabel('Promo line', { exact: true }).fill('0.5')
  await sleeper.getByLabel('Pays ×').fill('1.78')
  await sleeper.getByRole('button', { name: 'Add promo leg' }).click()
  await expect(sleeper.getByRole('list', { name: 'Promo legs' })).toContainText('Jayson Tatum · Over 0.5 Points · 1.78x')
  await run(page)
  await expect(overview(page).getByRole('link', { name: /^Sleeper/ }).getByText('promo leg')).toBeVisible()
})

for (const width of [1440, 390, 320]) {
  test(`the promo-leg fields fit at ${width} wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    const sleeper = await open(page, 'Sleeper')
    await sleeper.getByRole('button', { name: 'Promo legs' }).click()
    await sleeper.getByLabel('Find a line on the board').fill('tatum')
    await sleeper.getByRole('list', { name: 'Board lines' }).getByRole('button', { name: /Jayson Tatum/ }).first().click()
    await expect(sleeper.getByLabel('Pays ×')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  })
}
