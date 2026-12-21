import { chromium } from '../web/node_modules/playwright/index.mjs'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
const root = process.argv[2] || 'http://127.0.0.1:4173/GhostLens/'
const browser = await chromium.launch({ channel: 'msedge' })
const p = await browser.newPage()
const external = []
const json = async () => {
  const [dl] = await Promise.all([p.waitForEvent('download'), p.locator('#json').click()])
  return JSON.parse(readFileSync(await dl.path()))
}
try {
  await p.route(/^https:/, (route) => {
    external.push(new URL(route.request().url()).host)
    return route.abort()
  })
  await p.goto(root)
  const $ = (id) => p.locator('#' + id)
  const desktop = (await $('edition').textContent()) === 'Desktop'
  const feed = (path) => $('file').setInputFiles(path)
  const run = async (path) => {
    await feed(path)
    await $('analyze').click()
    await $('results').waitFor({ timeout: 90000 })
    return json()
  }
  await feed('.work/orbit.png')
  if (!desktop) {
    await $('weights').setInputFiles({
      name: 'invalid.onnx',
      mimeType: 'application/octet-stream',
      buffer: Buffer.from('bad'),
    })
    await p.waitForTimeout(300)
    assert.equal(await $('score').textContent(), '')
    await $('weights').setInputFiles('models/image.onnx')
    await $('remove').waitFor({ timeout: 30000 })
  }
  await $('analyze').click()
  await feed({ name: 'secret.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('invalid') })
  await p.waitForTimeout(2000)
  assert.equal(await $('score').textContent(), '')
  assert.equal(await $('results').isVisible(), false)
  console.log('PASS replaced in-flight image with invalid file')
  for (const [name, state] of [
    ['tampered', 'invalid'],
    ['signed_ai', 'untrusted'],
    ['remote', 'incomplete'],
    ['meta_exif_iptc_xmp', 'missing'],
  ]) {
    const r = await run('.work/provenance_fixtures/' + name + (name.startsWith('meta') ? '.jpg' : '.png'))
    console.log(name, r.verification, r.aiAssertionVerified, r.score)
    assert.equal(r.verification, state)
    assert.equal(r.aiAssertionVerified, false)
    assert.equal(r.actions.length, 0)
    assert(
      !/data:image|maker|latitude|gps|[\\/]Users|Alice|secret_photo|private_prompt|\.jpg|\.png|\.mp4|metadata":/i.test(
        JSON.stringify(r),
      ),
    )
    await $('clear').click()
  }
  if (!desktop) {
    await feed('.work/orbit.png')
    await $('remove').click()
    await $('remove').waitFor({ state: 'hidden' })
    assert.equal(
      await p.evaluate(async () => (await (await caches.open('ghostlens-verified-v1')).keys()).length),
      0,
    )
  }
  assert.deepEqual(external, [])
  console.log('PASS C2PA full UI + safe reports, zero external requests')
} finally {
  await browser.close()
}
