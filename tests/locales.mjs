import { chromium } from '../web/node_modules/playwright/index.mjs'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
const dictionary = JSON.parse(readFileSync('web/locales.json'))
assert.equal(Object.keys(dictionary).length, 21)
assert.equal(Object.keys(dictionary).at(-1), 'sv')
const browser = await chromium.launch({ channel: 'msedge' })
try {
  const page = await browser.newPage({ viewport: { width: 640, height: 400 }, reducedMotion: 'reduce' })
  await page.goto('http://127.0.0.1:4173/GhostLens/')
  for (const [code, row] of Object.entries(dictionary)) {
    assert.deepEqual(Object.keys(row), Object.keys(dictionary.en))
    assert(Object.values(row).every((v) => v.trim().length))
    await page.locator('#language').click()
    await page.locator('#options [lang="' + code + '"]').click({ timeout: 3000 })
    assert.equal((await page.locator('#choose').innerText()).trim(), row.choose)
    assert.equal(
      await page.locator('html').getAttribute('dir'),
      ['ar', 'ur', 'arz'].includes(code) ? 'rtl' : 'ltr',
    )
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), code)
    if (code === 'ar') await page.screenshot({ path: 'docs/screenshots/arabic.png', fullPage: true })
  }
  console.log(
    'PASS',
    Object.keys(dictionary).length,
    'locales',
    Object.keys(dictionary.en).length - 1,
    'keys, narrow layout, RTL',
  )
} finally {
  await browser.close()
}
