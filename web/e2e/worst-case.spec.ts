import type { Page } from '@playwright/test'
import { expect, test } from './test.ts'
import { serve, worstReport } from './worst-case.ts'

// The page holds up with the longest names, largest figures and lone items a run can bring (web/e2e/worst-case.ts).

const sideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

/** Where each match's text ends (not its box, which text can run out of), and how tall it stands. */
const texts = (page: Page, selector: string) =>
  page.locator(selector).evaluateAll((found) =>
    found.map((el) => {
      const range = document.createRange()
      range.selectNodeContents(el)
      const { left, right, height } = range.getBoundingClientRect()
      return { left, right, height, card: el.closest('.slip')?.getBoundingClientRect().right ?? Infinity }
    }),
  )

for (const [width, height] of [[320, 700], [360, 740], [375, 667], [390, 844], [641, 900], [768, 1024], [1101, 800], [1440, 900]]) {
  test.describe(`${width} wide`, () => {
    test.use({ viewport: { width, height } })

    test('nothing runs off the page or over its neighbour', async ({ page }) => {
      const report = worstReport()
      const [failed, , underdog] = report.platforms
      // A second row with an ordinary figure, to line up with the largest.
      report.platforms[0] = { ...underdog, id: failed.id, name: failed.name, estimated: false, slips: [{ ...underdog.slips[0], ev: 12.5, ev_pct: 0.00125 }] }
      await serve(page, report)
      await page.goto('/')
      await expect(page.locator('.overview-row')).toHaveCount(3)
      const [evs, pcts] = [await texts(page, '.o-ev'), await texts(page, '.o-pct')]
      expect(evs).toHaveLength(2)
      if (width > 640) evs.forEach((ev, i) => expect(ev.right).toBeLessThanOrEqual(pcts[i].left))
      for (const column of [evs, pcts]) expect(Math.abs(column[0].right - column[1].right)).toBeLessThan(1.5)
      expect(await sideways(page)).toBeLessThanOrEqual(0)
      // The card clips what runs past it, so the page's width wouldn't show a figure or an arrow lost off its edge.
      const spare = await page.locator('.overview-row').evaluateAll((rows) =>
        rows.map((row) => row.closest('ul')!.getBoundingClientRect().right - Math.max(...[...row.children].map((c) => c.getBoundingClientRect().right))),
      )
      for (const gap of spare) expect(gap).toBeGreaterThanOrEqual(16)

      await page.locator('.overview-row').first().click()
      await expect(page.getByRole('heading', { name: 'Underdog', exact: true })).toBeVisible()
      expect(await sideways(page)).toBeLessThanOrEqual(0)
      for (const name of await texts(page, '.slip .who')) expect(name.height).toBeLessThan(50) // two lines at most
      // Wider than a phone, a leg too long for its card scrolls inside it.
      if (width <= 640) for (const pick of await texts(page, '.slip .pick')) expect(pick.right).toBeLessThanOrEqual(pick.card)
    })
  })
}
