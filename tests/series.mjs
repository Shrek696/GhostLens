import { chromium, firefox } from '../web/node_modules/playwright/index.mjs'
import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
const [mode, ...names] = process.argv.slice(2)
const desktop = mode === 'desktop'
const deep = desktop && process.env.TEST_DEEP === '1'
const local = desktop
  ? 'http://127.0.0.1:' +
    readFileSync(process.env.GHOSTLENS_PORT_FILE || '.work/runtime/port', 'utf8') +
    '/'
  : 'http://127.0.0.1:4173/GhostLens/'
const context =
  mode === 'firefox'
    ? await firefox.launchPersistentContext('.work/firefox-test', {
        headless: true,
      })
    : await chromium.launchPersistentContext('.work/test-' + mode, {
        headless: true,
        channel: 'msedge',
        viewport: { width: 1366, height: 850 },
      })
const p = context.pages()[0]
const ext = []
context.on('request', (req) => {
  if (!req.url().startsWith('http') || req.url().startsWith('http://127.0.0.1:')) return
  const item = {
    host: new URL(req.url()).host,
    method: req.method(),
    bytes: req.postDataBuffer()?.length || 0,
  }
  ext.push(item)
  console.log('EXTERNAL', item)
})
p.on('pageerror', (e) => console.log('pageerror', e.message.slice(0, 200)))
p.on('console', (m) => {
  if (['warning', 'error'].includes(m.type()) && !m.text().includes('session_state'))
    console.log(m.type(), m.text().slice(0, 200))
})
if (mode === 'cpu')
  await p.addInitScript(() => Object.defineProperty(navigator, 'gpu', { value: undefined }))
try {
  await p.goto(local)
  await p.locator('#choose').waitFor()
  console.log(
    'version',
    context.browser()?.version(),
    await p.evaluate(() => navigator.storage.estimate()),
  )
  if (mode === 'gpu' || mode === 'cpu' || mode === 'firefox' || desktop)
    await context.route(/^https:/, (route) => route.abort())
  if (mode === 'cold') {
    // Drop verified test entries in this isolated Playwright profile only.
    await p.evaluate(() => caches.delete('ghostlens-verified-v1'))
  }
  let coldHits = 0
  for (const name of names) {
    const begin = Date.now(),
      path = '.work/' + name
    const kind = /\.(mp4|webm|mov|avi|mkv)$/.test(name) ? 'video' : 'image'
    await p.locator('#file').setInputFiles(path)
    await p.locator('#analyze').waitFor({ timeout: 15000 })
    if (!desktop && !(await p.locator('#remove').isVisible({ timeout: 1000 })) && mode !== 'cold') {
      console.log('local model import', kind)
      await p.locator('#weights').setInputFiles('models/' + kind + '.onnx')
      for (let i = 0; i < 50; i++) {
        await p.waitForTimeout(1000)
        if (await p.locator('#remove').isVisible()) break
        console.log('import state', await p.locator('#status').textContent())
        if (!(await p.locator('#progress').isVisible())) throw Error('import failed')
      }
    }
    if (deep && kind === 'video') await p.locator('#deep').check()
    await p.locator('#analyze').click()
    let prev = ''
    for (let i = 0; i < 4200; i++) {
      await p.waitForTimeout(500)
      const status = await p.locator('#status').textContent()
      if (prev !== status && !status.includes('MB')) console.log(name, status, Date.now() - begin)
      prev = status
      if (!(await p.locator('#progress').isVisible())) break
    }
    if (!(await p.locator('#results').isVisible())) {
      console.log('FAIL', name, await p.locator('#status').textContent())
      process.exitCode = 1
      await p.locator('#clear').click()
      continue
    }
    const [dl] = await Promise.all([p.waitForEvent('download'), p.locator('#json').click()])
    const r = JSON.parse(readFileSync(await dl.path()))
    console.log(
      'RESULT',
      name,
      r.engine,
      r.score,
      r.verification,
      r.aiAssertionVerified,
      r.samples.length,
      Date.now() - begin,
    )
    assert(Number.isFinite(r.score))
    if (mode === 'cold') {
      if (!coldHits) {
        assert(ext.length > 0 && ext[0].host === 'huggingface.co')
        assert(ext.every(v => v.method === 'GET' && v.bytes===0 && /(^|\.)(huggingface\.co|hf\.co)$/.test(v.host)))
        coldHits = ext.length
        console.log('Cold requests',coldHits)
        await context.route(/^https:/,route => route.abort())
      } else {
        assert.equal(ext.length,coldHits)
        console.log('Warm run with blocked HTTPS, zero additional requests')
      }
    }
    if (name === 'timing.mov') {
      const expected = JSON.parse(readFileSync('.work/timing.json'))
      assert.equal(r.width, 180)
      assert.equal(r.height, 320)
      const times = r.samples.flatMap((c) => c.times)
      console.log('PTS', r.durationSeconds, times.join(' '))
      assert(times.every((t) => expected.some((v) => Math.abs(v - t) < 0.0015)))
      if (deep)
        assert.deepEqual(
          times,
          expected.filter((v, i) => !(i % 2)),
        )
    }
    if (deep && kind === 'video') {
      assert(r.deep && r.samples.length >= 2 && r.samples.length <= 8)
      for (const [i, sample] of r.samples.entries()) {
        assert(sample.times.length > 0 && sample.times.length <= 64)
        assert(sample.times.every((t, j) => !j || t > sample.times[j - 1]))
        assert(!i || r.samples[i - 1].end < sample.start)
        console.log('WINDOW', sample.start, sample.end, sample.times.length, sample.score)
      }
      const mean = r.samples.reduce((sum, item) => sum + item.score, 0) / r.samples.length
      assert(Math.abs(r.score - mean) < 1e-6)
      await p.screenshot({
        path: 'docs/screenshots/desktop-deep.png',
        fullPage: true,
      })
    }
    if (!desktop && name.startsWith('gpttrace-video-v8/')) {
      const fixture = name.split('/').at(-1)
      const directory = '.work/gpttrace-video-v8/'
      const expected = JSON.parse(readFileSync(directory + 'reference.json'))['e2e/' + fixture]
        .frames
      const reference = JSON.parse(readFileSync(directory + 'parity_frames.json'))[
        'e2e_' + fixture.replace('.mp4', '')
      ]
      const errors = r.samples.map((sample, i) => Math.abs(sample.score - reference[i]))
      console.log(
        'REFERENCE',
        fixture,
        'median delta',
        Math.abs(r.score - expected),
        'max frame delta',
        Math.max(...errors),
      )
      assert(Math.abs(r.score - expected) < 0.02)
      assert.equal(errors.length, 16)
      assert(Math.max(...errors) < 0.02)
    }
    if (name.includes('orbit')) assert(Math.abs(r.score - 0.8332521) < 0.0002)
    if (!desktop && name.includes('testsrc'))
      await p.screenshot({
        path: 'docs/screenshots/web-video.png',
        fullPage: true,
      })
    await p.locator('#clear').click()
  }
  if (mode !== 'cold') assert.equal(ext.length, 0)
  console.log('END', mode, 'external requests', ext.length)
} finally {
  await context.close()
}
