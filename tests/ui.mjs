import { chromium, firefox } from '../web/node_modules/playwright/index.mjs'
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import assert from 'node:assert/strict'
const [target = 'web', mode = 'image', url = 'http://127.0.0.1:4173/GhostLens/'] = process.argv.slice(2)
const desktop = target === 'desktop'
const video = mode === 'video'
const root = '.work/',
  out = 'docs/screenshots/'
mkdirSync(out, { recursive: true })
const start = Date.now()
const browser =
  target === 'firefox'
    ? await firefox.launch({ headless: true })
    : await chromium.launch({ channel: 'msedge', headless: true })
const context = await browser.newContext({
  viewport: { width: 1366, height: 850 },
  reducedMotion: 'reduce',
})
const page = await context.newPage()
const requests = []
const external = () => requests.filter((v) => v.host !== '127.0.0.1')
const label = target + '-' + mode
page.on('request', (req) => {
  const u = new URL(req.url())
  if (!u.protocol.startsWith('http')) return
  const item = { host: u.hostname, method: req.method(), bytes: req.postDataBuffer()?.length || 0 }
  if (item.host !== '127.0.0.1') console.log('external', item)
  requests.push(item)
})
page.on('pageerror', (err) => console.log('pageerror', err.message.slice(0, 200)))
page.on('console', (m) => {
  if (['warning', 'error'].includes(m.type())) console.log(m.type(), m.text().slice(0, 160))
})
const look = (s) => page.locator('#' + s)
const click = (s) => look(s).click({ timeout: 8000 })
const snap = async (s) => page.screenshot({ path: out + s + '.png', fullPage: true })
async function choose(f) {
  await look('file').setInputFiles(f)
  await look('workspace').waitFor({ state: 'visible', timeout: 12000 })
}
async function analyze(file, suffix, expect = true) {
  await choose(file)
  const begin = Date.now()
  await click('analyze')
  let last = ''
  for (let i = 0; i < 2000; i++) {
    const msg = await look('status').textContent()
    if (msg !== last && !msg.includes(' MB')) console.log(suffix, Date.now() - begin, msg)
    last = msg
    if (await look('results').isVisible()) break
    if (!(await look('progress').isVisible()) && msg) break
    await page.waitForTimeout(500)
  }
  if (!expect) {
    assert(!(await look('results').isVisible()))
    assert.equal(await look('score').textContent(), '')
    return
  }
  if (!(await look('results').isVisible())) throw Error('No result ' + last)
  const [dl] = await Promise.all([page.waitForEvent('download'), click('json')])
  const report = JSON.parse(readFileSync(await dl.path()))
  const raw = JSON.stringify(report)
  assert(!/data:image|\.png|\.mp4|metadata":|\.jpg|secret-name|C:\\\\|userName/.test(raw))
  assert(Number.isFinite(report.score))
  console.log(
    'RESULT',
    suffix,
    report.engine,
    report.score,
    report.verification,
    report.samples.length,
    Date.now() - begin,
  )
  if (!desktop && video) {
    assert.equal(report.samples.length, 16)
    assert(Math.abs(report.score + 3.8295) < 0.02)
  }
  if (suffix === 'first') {
    await snap(label)
    if (video) {
      await look('timeline').locator('button').first().click()
      await page.waitForTimeout(250)
      console.log('seek', await look('player').evaluate((v) => v.currentTime))
    }
    if (target !== 'firefox') {
      await page.evaluate(() => {
        window.print = () => {}
      })
      await click('pdf')
      await page.emulateMedia({ media: 'print' })
      const pdf = await page.pdf({ format: 'A4', path: root + label + '.pdf' })
      assert(pdf.length > 9000)
      await page.emulateMedia({ media: 'screen' })
      console.log('PDF bytes', pdf.length)
    }
  }
  await click('clear')
  assert.equal(await look('score').textContent(), '')
  assert.equal(await look('timeline').locator('button').count(), 0)
  return report.score
}
try {
  console.log(browser.version(), target, mode, url)
  await page.goto(url)
  await look('choose').waitFor()
  if (desktop) assert.equal(await look('edition').textContent(), 'Desktop')
  if (!video) {
    await snap(target + '-home')
    const pic = root + 'orbit.png'
    const first = await analyze(pic, 'first')
    assert(Math.abs(first - 0.8332521) < 0.0002)
    const cold = external().length
    if (!desktop) await context.route(/^https:/, (route) => route.abort())
    const second = await analyze(
      { name: 'secret-name.txt', mimeType: 'text/plain', buffer: readFileSync(pic) },
      'renamed',
    )
    assert(Math.abs(first - second) < 0.0002)
    assert.equal(external().length, cold)
    await analyze(root + 'engine_fixtures/engine_c_portrait_rgba.png', 'rgba')
    for (const name of [
      'sample.jpg',
      'sample.webp',
      'sample.avif',
      'camera1.jpg',
      'camera2.jpg',
      'edited.jpg',
      'capture.png',
    ]) {
      if ((await import('node:fs')).existsSync(root + name)) await analyze(root + name, name)
    }
    await choose(pic)
    await click('analyze')
    await click('cancel')
    assert(!(await look('results').isVisible()))
    await click('clear')
    await look('file').setInputFiles({
      name: 'fake.jpg',
      mimeType: 'image/jpeg',
      buffer: Buffer.from('bad'),
    })
    await page.waitForTimeout(300)
    assert(!(await look('results').isVisible()))
    assert((await look('status').textContent()).length > 5)
    if (!desktop) {
      await page.evaluate(async () => {
        const c = await caches.open('ghostlens-verified-v1')
        for (const k of await c.keys()) await c.put(k, new Response('corrupt'))
      })
      await analyze(pic, 'badCache', false)
      await click('clear')
      await analyze(pic, 'offline-missing', false)
      await context.unrouteAll()
    }
    await click('language')
    await look('options').locator('[lang="sv"]').click()
    assert.equal((await look('choose').textContent()).trim(), 'Välj fil')
    await page.setViewportSize({ width: 640, height: 400 })
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    console.log('PASS rename, clear, cancel, bad file, locale, narrow layout')
  } else {
    await analyze(root + 'gpttrace-video-v8/testsrc_720p30.mp4', 'first')
  }
  assert(
    external().every(
      (i) =>
        !desktop && i.method === 'GET' && !i.bytes && /(^|\.)hf\.co$|^huggingface\.co$/.test(i.host),
    ),
  )
  console.log('PASS', label, Date.now() - start, 'ms', external())
} finally {
  await browser.close()
}
