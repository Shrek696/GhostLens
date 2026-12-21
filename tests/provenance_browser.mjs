/**
 * Browser verification & Python parity test for web/provenance.ts.
 *
 * Runs Vite dev/preview server from web/ over localhost with a temporary harness
 * in .work/provenance_web_harness/, blocks ALL non-local network requests, and
 * asserts exact Evidence parity with .work/provenance_fixtures/python_baseline.json.
 */

import assert from 'node:assert/strict'
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(__dirname, '..')
const webDir = path.join(repoRoot, 'web')
const fixtureDir = path.join(repoRoot, '.work', 'provenance_fixtures')
const harnessDir = path.join(repoRoot, '.work', 'provenance_web_harness')
const require = createRequire(import.meta.url)

const { chromium } = require(path.join(webDir, 'node_modules', 'playwright'))
const { createServer } = await import(
  'file://' + path.join(webDir, 'node_modules', 'vite', 'dist', 'node', 'index.js').replace(/\\/g, '/')
)

const SENSITIVE_STRINGS = [
  'Alice',
  'Secret',
  'Test Org',
  'secret_photo',
  '<script>',
  'alert(1)',
  'prompt',
  'com.vendor.custom_action',
  '127.0.0.1',
  'never-fetch',
  '37.7749',
  'alice@example.com',
  'Macintosh',
  'SERIAL123',
  'Byline',
  'Caption',
  'Copyright',
  'secret_keyword',
  'ENTITY',
  'DOCTYPE',
]

async function run() {
  const baselinePath = path.join(fixtureDir, 'python_baseline.json')
  assert.ok(fs.existsSync(baselinePath), 'Run tests/provenance_test.py first to create baseline')
  const pythonBaseline = JSON.parse(fs.readFileSync(baselinePath, 'utf8'))

  fs.mkdirSync(harnessDir, { recursive: true })
  fs.writeFileSync(
    path.join(harnessDir, 'index.html'),
    `<!doctype html>
<html>
  <body>
    <script type="module">
      import { inspect, disposeProvenance } from '/provenance.ts';
      window.__ghostlens = { inspect, disposeProvenance };
    </script>
  </body>
</html>
`,
  )

  // Serve Vite from webDir with an fs allow rule for harnessDir and mount harness HTML via middleware.
  const server = await createServer({
    root: webDir,
    server: {
      host: '127.0.0.1',
      port: 0,
      strictPort: false,
      fs: { allow: [repoRoot] },
    },
    plugins: [
      {
        name: 'provenance-harness',
        configureServer(srv) {
          srv.middlewares.use('/__harness.html', async (_req, res) => {
            const raw = fs.readFileSync(path.join(harnessDir, 'index.html'), 'utf8')
            const html = await srv.transformIndexHtml('/__harness.html', raw)
            res.setHeader('Content-Type', 'text/html')
            res.end(html)
          })
          srv.middlewares.use('/__fixtures/', (req, res) => {
            const name = path.basename(req.url || '')
            const fp = path.join(fixtureDir, name)
            if (!fs.existsSync(fp)) {
              res.statusCode = 404
              res.end('not found')
              return
            }
            const ext = path.extname(name).toLowerCase()
            const mime =
              ext === '.png'
                ? 'image/png'
                : ext === '.jpg' || ext === '.jpeg'
                  ? 'image/jpeg'
                  : ext === '.pem'
                    ? 'application/x-pem-file'
                    : ext === '.txt'
                      ? 'text/plain'
                      : ext === '.webm'
                        ? 'video/webm'
                        : 'application/octet-stream'
            res.setHeader('Content-Type', mime)
            res.end(fs.readFileSync(fp))
          })
        },
      },
    ],
    logLevel: 'error',
  })

  await server.listen()
  const address = server.httpServer.address()
  assert.ok(address && typeof address === 'object')
  const origin = `http://127.0.0.1:${address.port}`

  const blockedRequests = []
  const launchOptions = { headless: true }
  let browser
  try {
    browser = await chromium.launch(launchOptions)
  } catch {
    browser = await chromium.launch({ ...launchOptions, channel: 'msedge' })
  }
  try {
    const context = await browser.newContext()
    const page = await context.newPage()

    await page.route('**/*', (route) => {
      const url = route.request().url()
      if (url.startsWith(origin) || url.startsWith('blob:') || url.startsWith('data:')) {
        return route.continue()
      }
      blockedRequests.push(url)
      return route.abort()
    })

    await page.goto(`${origin}/__harness.html`, { waitUntil: 'networkidle' })
    await page.waitForFunction(() => Boolean(window.__ghostlens?.inspect), null, { timeout: 15000 })

    const caPem = fs.readFileSync(path.join(fixtureDir, 'test_ca.pem'), 'utf8')
    const otherCaPem = fs.readFileSync(path.join(fixtureDir, 'other_ca.pem'), 'utf8')

    const cases = [
      { key: 'signed_ai_default_trust', file: 'signed_ai.png', mime: 'image/png', opts: undefined },
      {
        key: 'signed_ai_no_trust',
        file: 'signed_ai.png',
        mime: 'image/png',
        opts: { trustAnchorsPem: '' },
      },
      {
        key: 'signed_ai_trusted',
        file: 'signed_ai.png',
        mime: 'image/png',
        opts: { trustAnchorsPem: caPem },
      },
      {
        key: 'signed_ai_wrong_ca',
        file: 'signed_ai.png',
        mime: 'image/png',
        opts: { trustAnchorsPem: otherCaPem },
      },
      {
        key: 'signed_ai_url_rejected',
        file: 'signed_ai.png',
        mime: 'image/png',
        opts: { trustAnchorsPem: 'https://example.com/evil.pem' },
      },
      {
        key: 'signed_camera_trusted',
        file: 'signed_camera.png',
        mime: 'image/png',
        opts: { trustAnchorsPem: caPem },
      },
      { key: 'tampered', file: 'tampered.png', mime: 'image/png', opts: { trustAnchorsPem: caPem } },
      { key: 'corrupted', file: 'corrupted.png', mime: 'image/png', opts: { trustAnchorsPem: caPem } },
      { key: 'remote', file: 'remote.png', mime: 'image/png', opts: { trustAnchorsPem: caPem } },
      { key: 'unsigned', file: 'unsigned.png', mime: 'image/png', opts: { trustAnchorsPem: caPem } },
      {
        key: 'unsupported_txt',
        file: 'note.txt',
        mime: 'text/plain',
        opts: { trustAnchorsPem: caPem },
      },
      {
        key: 'unsupported_webm',
        file: 'clip.webm',
        mime: 'video/webm',
        opts: { trustAnchorsPem: caPem },
      },
      {
        key: 'meta_jpeg',
        file: 'meta_exif_iptc_xmp.jpg',
        mime: 'image/jpeg',
        opts: { trustAnchorsPem: '' },
      },
      {
        key: 'adv_jpeg',
        file: 'meta_adversarial.jpg',
        mime: 'image/jpeg',
        opts: { trustAnchorsPem: '' },
      },
    ]

    const browserResults = {}
    for (const c of cases) {
      const ev = await page.evaluate(
        async ({ origin, file, mime, opts }) => {
          const res = await fetch(`${origin}/__fixtures/${file}`)
          const buf = await res.arrayBuffer()
          const f = new File([buf], file, { type: mime })
          return await window.__ghostlens.inspect(f, opts)
        },
        { origin, ...c },
      )
      browserResults[c.key] = ev

      // Contract & privacy checks
      assert.deepEqual(Object.keys(ev).sort(), ['actions', 'ai', 'metadata', 'state'])
      const serialized = JSON.stringify(ev)
      for (const bad of SENSITIVE_STRINGS) {
        assert.ok(
          !serialized.includes(bad),
          `Case ${c.key} leaked forbidden token "${bad}": ${serialized}`,
        )
      }
      for (const [k, v] of Object.entries(ev.metadata)) {
        assert.equal(typeof k, 'string')
        assert.equal(typeof v, 'string')
        assert.ok(!v.includes('<') && !v.includes('>'), `Markup in metadata.${k}`)
      }

      if (c.key === 'signed_ai_url_rejected') {
        assert.equal(ev.state, 'untrusted')
        assert.equal(ev.metadata.trust_list, 'none')
        continue
      }

      const py = pythonBaseline[c.key]
      assert.ok(py, `Missing python baseline for ${c.key}`)
      assert.equal(ev.state, py.state, `State mismatch on ${c.key}: web=${ev.state} py=${py.state}`)
      assert.equal(ev.ai, py.ai, `AI flag mismatch on ${c.key}: web=${ev.ai} py=${py.ai}`)
      assert.deepEqual(ev.actions, py.actions, `Actions mismatch on ${c.key}`)
      // Compare core technical metadata keys when present in both
      const metaKeys = [
        'verification_mode',
        'trust_list',
        'format',
        'signature_alg',
        'digital_source_type',
        'ocsp_status',
        'remote_manifest',
        'unsigned_metadata',
        'exif_make',
        'exif_model',
        'exif_orientation',
        'exif_software',
        'exif_exposure_time',
        'exif_f_number',
        'exif_exposure_program',
        'exif_iso',
        'exif_datetime_original',
        'exif_metering_mode',
        'exif_flash',
        'exif_focal_length',
        'exif_color_space',
        'exif_exposure_mode',
        'exif_white_balance',
        'exif_focal_length_35mm',
        'exif_scene_capture_type',
        'exif_lens_make',
        'iptc_date_created',
        'iptc_originating_program',
        'iptc_digital_source_type',
        'xmp_creator_tool',
      ]
      for (const mk of metaKeys) {
        if (mk in py.metadata || mk in ev.metadata) {
          assert.equal(
            ev.metadata[mk],
            py.metadata[mk],
            `metadata.${mk} mismatch on ${c.key}: web=${ev.metadata[mk]} py=${py.metadata[mk]}`,
          )
        }
      }
      console.log(`PASS ${c.key}: state=${ev.state} ai=${ev.ai} actions=${JSON.stringify(ev.actions)}`)
    }

    await page.evaluate(() => window.__ghostlens.disposeProvenance())
    assert.deepEqual(
      blockedRequests,
      [],
      `Unexpected external requests: ${JSON.stringify(blockedRequests)}`,
    )
    console.log('PASS zero external requests')
    console.log(`ALL ${cases.length} browser parity checks passed`)
  } finally {
    await browser.close()
    await server.close()
  }
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})
