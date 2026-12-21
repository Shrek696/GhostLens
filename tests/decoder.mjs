import { chromium } from '../web/node_modules/playwright/index.mjs'
import { readFileSync, readdirSync } from 'node:fs'
import assert from 'node:assert/strict'
const web = process.argv[2] || 'http://127.0.0.1:4174/GhostLens/'
const worker = readdirSync('dist/GhostLens/assets').find((v) => /^decoder-.*\.js$/.test(v))
const browser = await chromium.launch({ channel: 'msedge', headless: true })
try {
  const page = await browser.newPage()
  const external = []
  await page.route(/^https:/, (r) => {
    external.push(new URL(r.request().url()).host)
    return r.abort()
  })
  await page.goto(web)
  await page.evaluate(() => {
    const input = document.createElement('input')
    input.id = 'fixture'
    input.type = 'file'
    document.body.append(input)
  })
  const expected = JSON.parse(readFileSync('.work/timing.json'))
  for (const name of [
    'timing.mov',
    'bars.mkv',
    'bars.avi',
    'bars.webm',
    'bars.mov',
    'gpttrace-video-v8/testsrc_720p30.mp4',
    'gpttrace-video-v8/noise_360p24.mp4',
    'orbit.png',
  ]) {
    await page.locator('#fixture').setInputFiles('.work/' + name)
    const result = await page.locator('#fixture').evaluate(
      (input, worker) =>
        new Promise((resolve, reject) => {
          const w = new Worker('./assets/' + worker, { type: 'module' })
          const timer = setTimeout(() => {
            w.terminate()
            reject(Error('timeout'))
          }, 100000)
          w.onmessage = ({ data: { frames, ...rest } }) => {
            clearTimeout(timer)
            w.terminate()
            resolve({ ...rest, sizes: frames?.map((f) => f.length) })
          }
          w.onerror = () => {
            clearTimeout(timer)
            w.terminate()
            reject(Error('worker'))
          }
          w.postMessage(input.files[0])
        }),
      worker,
    )
    const { sizes, ...media } = result
    console.log(name, JSON.stringify(media))
    if (name === 'orbit.png') assert.equal(media.error, 'decode')
    else {
      assert.equal(sizes?.length, 16)
      assert(sizes.every((n) => n === 448 * 448 * 3))
      if (name === 'timing.mov') {
        assert.equal(media.width, 180)
        assert.equal(media.height, 320)
        const ok = media.times.every((t) => expected.some((v) => Math.abs(v - t) < 0.0015))
        console.log('source PTS match', ok)
        if (!ok || Math.abs(media.duration - 7.15) > 0.1) process.exitCode = 1
      }
    }
  }
  assert.deepEqual(external, [])
} finally {
  await browser.close()
}
