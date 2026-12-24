import { expect, test } from './test.ts'
import { serve, worstReport } from './worst-case.ts'

// The page holds up with the longest names, largest figures and lone items a run can bring (web/e2e/worst-case.ts).

for (const [width, height] of [[320, 700], [390, 844], [768, 1024], [1440, 900]]) {
  test.describe(`${width} wide`, () => {
    test.use({ viewport: { width, height } })

    test('nothing runs off the page or over its neighbour', async ({ page }) => {
      await serve(page, worstReport())
      await page.goto('/')
      const overview = page.getByRole('region', { name: 'Overview' })
      const best = overview.getByRole('link', { name: /^Underdog/ })
      const [ev, pct] = [(await best.locator('.o-ev').boundingBox())!, (await best.locator('.o-pct').boundingBox())!]
      const text = await best.locator('.o-ev').evaluate((el) => {
        const range = document.createRange()
        range.selectNodeContents(el)
        return range.getBoundingClientRect().width
      })
      expect(text).toBeLessThanOrEqual(ev.width + 0.5) // the figure stays inside its own column
      expect(ev.x + ev.width <= pct.x || ev.y + ev.height <= pct.y).toBe(true)
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)

      await best.click()
      await expect(page.getByRole('heading', { name: 'Underdog', exact: true })).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
      const slip = page.locator('.slip').first()
      const card = (await slip.boundingBox())!
      for (const pick of await slip.locator('.pick').all()) {
        const box = (await pick.boundingBox())!
        expect(box.x + box.width).toBeLessThanOrEqual(card.x + card.width)
      }
      for (const name of await slip.locator('.who').all()) expect((await name.boundingBox())!.height).toBeLessThan(50) // two lines at most
    })
  })
}

test('one of something is not many', async ({ page }) => {
  await serve(page, worstReport())
  await page.goto('/#sleeper')
  await expect(page.getByRole('link', { name: /^Sleeper/ })).toContainText('1 leg priced')
  await expect(page.getByText('· 1 line', { exact: true })).toBeVisible()
  await expect(page.getByText('1 line on the board had no usable two-sided book price.')).toBeVisible()
})
