import registry from '../shared/models.json'
import langs from './locales.json'
import { run, desktop, quit, type Result } from './client'
import { detect } from './format'
import { saved, remove, weights, type Kind } from './cache'

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T
const input = (id: string) => $<HTMLInputElement>(id)
const btn = (id: string) => $<HTMLButtonElement>(id)
const show = (id: string, yes = true) => ($(id).hidden = !yes)
const text = (id: string, s: string) => ($(id).textContent = s)
const player = $<HTMLVideoElement>('player'),
  still = $<HTMLImageElement>('still'),
  progress = $<HTMLProgressElement>('progress')
const dictionary: Record<string, Record<string, string>> = langs
let code = 'en'
try {
  code = localStorage.getItem('ghostlens.locale') || 'en'
} catch {}
if (!Object.hasOwn(langs, code)) code = 'en'
const t = (key: string) => dictionary[code][key] || dictionary.en[key] || key
let selected: File | undefined,
  kind: Kind = 'image',
  src = '',
  generation = 0,
  controller: AbortController | undefined
let result: Result | undefined,
  date = '',
  cached = false,
  phase = '',
  quota = false,
  failed = false
const model = () => registry[kind === 'video' && desktop ? 'mars' : kind]
const mb = (n: number) =>
  n > 0 && n < 100000 ? (n / 1000).toFixed(1) + ' kB' : (n / 1e6).toFixed(1) + ' MB'
const sec = (n: number) => n.toFixed(3) + ' s'
const fmt = (n: number) => n.toFixed(5)
const status = (s = '') => {
  phase = s
  text('status', s ? t(s) : '')
}
function updateModel() {
  const m = model()
  text(
    'modelText',
    m.name +
      ' · ' +
      mb(m.size) +
      ' · ' +
      m.revision.slice(0, 12) +
      ' · ' +
      m.license +
      '\n' +
      (desktop ? t('local') : cached ? t('cached') : t('download')),
  )
  show('modelTools', !desktop)
  show('remove', cached)
}
async function refresh() {
  const ticket = generation
  const present = !desktop && (await saved(kind))
  if (ticket !== generation) return
  cached = present
  updateModel()
}
function tick(s: string, n?: number, total?: number) {
  if (s === 'quota') quota = true
  if (s === 'infer' && kind === 'video' && desktop && n !== undefined) {
    status('infer')
    text('status', t('infer') + ' · ' + n + ' / ' + total + ' · ' + t('slow'))
    if (total) {
      progress.max = total
      progress.value = n
    }
    return
  }
  if (s === 'fallback') {
    status('probe')
    text('status', t('probe') + ' · WASM CPU')
    return
  }
  status(s)
  if (n !== undefined && total) {
    progress.max = total
    progress.value = n
    const label = total > 10000 ? mb(n) + ' / ' + mb(total) : n + ' / ' + total
    text('status', t(s) + ' · ' + label)
  } else progress.removeAttribute('value')
}
function resetResult() {
  result = undefined
  date = ''
  quota = false
  failed = false
  show('results', false)
  for (const id of [
    'score',
    'method',
    'summary',
    'meaning',
    'scope',
    'credential',
    'actions',
    'metadata',
    'timeline',
    'print',
    'caution',
  ])
    $(id).replaceChildren()
  status()
}
function busy(value: boolean) {
  for (const id of ['analyze', 'import', 'remove', 'deep']) btn(id).disabled = value
  show('progress', value)
  show('cancel', value)
  progress.removeAttribute('value')
}
function stop() {
  generation++
  controller?.abort()
  controller = undefined
  busy(false)
  resetResult()
}
function clear() {
  stop()
  selected = undefined
  player.pause()
  player.removeAttribute('src')
  player.load()
  still.removeAttribute('src')
  if (src) URL.revokeObjectURL(src)
  src = ''
  input('file').value = input('weights').value = ''
  input('deep').checked = false
  for (const id of ['facts', 'modelText']) text(id, '')
  show('workspace', false)
  show('hero')
  input('zoom').value = '1'
  still.removeAttribute('style')
  show('still', false)
  show('player', false)
}
function fail(key: string) {
  resetResult()
  failed = true
  phase = key
  text('status', t('failed') + ' · ' + t(key))
}
async function choose(file?: File) {
  if (!file) return
  clear()
  const ticket = generation
  try {
    const v = await detect(file, desktop)
    if (ticket !== generation) return
    selected = v.file
    kind = v.kind
    const video = kind === 'video'
    src = URL.createObjectURL(selected)
    text('facts', selected.type + ' · ' + mb(selected.size))
    const info = (w: number, h: number, duration = 0) => {
      if (src && (video ? player.src : still.src) === src && selected)
        text(
          'facts',
          selected.type +
            ' · ' +
            w +
            ' × ' +
            h +
            ' · ' +
            mb(selected.size) +
            (duration > 0 ? ' · ' + duration.toFixed(2) + ' s' : ''),
        )
    }
    if (video) {
      player.onerror = () => {
        if (player.src === src)
          $('timeline')
            .querySelectorAll('button')
            .forEach((b) => (b.disabled = true))
      }
      player.onloadedmetadata = () => info(player.videoWidth, player.videoHeight, player.duration)
      player.src = src
    } else {
      still.onload = () => info(still.naturalWidth, still.naturalHeight)
      still.src = src
    }
    show('still', !video)
    show('zoom', !video)
    show('player', video)
    show('deepWrap', video && desktop)
    show('workspace')
    show('hero', false)
    cached = false
    updateModel()
    $('modelInfo').setAttribute('open', '')
    await refresh()
    if (ticket === generation) btn('analyze').focus()
  } catch {
    if (ticket === generation) fail('decode')
  }
}
function report(r: Result) {
  const m = model(),
    e = r.evidence
  const scope =
    r.method === 'gpttrace'
      ? '16 × 448² · median(logit) ∈ ℝ'
      : r.method === 'mars'
        ? r.clips.map((c) => c.times.length + '/64').join(' + ') + ' · mean(fake_prob) ∈ [0,1]'
        : '256² · softmax(fake) ∈ [0,1]'
  const message = e.state === 'trusted' ? (e.ai ? t('ai') : t('trusted')) : t('done')
  const check = 'C2PA · ' + t(e.state)
  const label = t(r.method) + ' · ' + scope + (r.deep ? ' · ' + t('deep') : '')
  const caution = [t('caution'), r.clips.length ? t('audio') : '', t('other')]
    .filter(Boolean)
    .join(' ')
  return {
    date,
    locale: code,
    summary: message,
    model: m.name,
    revision: m.revision,
    method: label,
    engine: r.engine,
    codec: r.codec,
    score: r.score,
    interpretation: t('higher'),
    width: r.width,
    height: r.height,
    deep: !!r.deep,
    durationSeconds: r.duration,
    samples: r.clips.map((c) => ({ start: c.start, end: c.end, score: c.score, times: c.times })),
    credentials: check,
    verification: e.state,
    aiAssertionVerified: e.state === 'trusted' && e.ai,
    actions: e.state === 'trusted' ? e.actions : [],
    trustSnapshot: e.metadata.trust_list === 'local_pem' ? '2026-12-20' : null,
    limitations: caution,
  }
}
function render() {
  if (!result) return
  const r = result,
    p = report(r),
    m = model()
  text('summary', p.summary)
  text('meaning', p.interpretation)
  text('score', fmt(r.score))
  text('method', m.name + ' · ' + p.method)
  const ranges = r.clips.map((c) => [c.start, c.end]).sort((a, b) => a[0] - b[0])
  text(
    'scope',
    t('scope') +
      ' · ' +
      r.width +
      ' × ' +
      r.height +
      (r.duration
        ? ' · ' +
          sec(r.duration) +
          ' · ' +
          ranges.map(([a, b]) => (a === b ? sec(a) : sec(a) + ' – ' + sec(b))).join(' / ')
        : ''),
  )
  text('credential', p.credentials)
  text('actions', p.actions.join(' · '))
  text('caution', p.limitations)
  text(
    'metadata',
    [
      m.name,
      m.source,
      m.revision,
      r.engine,
      r.codec || '',
      date,
      'C2PA · ' + (p.trustSnapshot || '—'),
      JSON.stringify(r.evidence.metadata, null, 2),
    ]
      .filter(Boolean)
      .join('\n'),
  )
  $('timeline').replaceChildren()
  for (const c of r.clips.slice().sort((a, b) => a.start - b.start)) {
    const b = document.createElement('button'),
      img = document.createElement('img'),
      label = document.createElement('span')
    img.alt = ''
    img.src = c.thumb
    label.textContent =
      sec(c.start) + (c.end > c.start ? ' – ' + sec(c.end) : '') + ' · ' + fmt(c.score)
    b.append(img, label)
    b.onclick = () => {
      player.pause()
      player.currentTime = c.start
      player.focus()
    }
    b.disabled = !!player.error
    $('timeline').append(b)
  }
  show('results')
}
async function perform(local?: File) {
  if (!selected || controller) return
  stop()
  const ticket = generation,
    file = selected,
    ac = (controller = new AbortController())
  const notify = (s: string, n?: number, total?: number) => {
    if (ticket === generation) tick(local && s === 'download' ? 'import' : s, n, total)
  }
  busy(true)
  try {
    if (local) {
      await weights(kind, ac.signal, notify, local)
      if (ticket === generation) status('cached')
    } else {
      const value = await run(file, kind, input('deep').checked, ac.signal, notify)
      if (ticket !== generation || file !== selected) return
      result = value
      date = new Date().toISOString()
      render()
      status(quota ? 'quota' : '')
      $('summary').tabIndex = -1
      $('summary').focus()
    }
  } catch (e) {
    if (ticket !== generation) return
    const reason = e instanceof Error ? e.message : ''
    fail(['decode', 'quota', 'busy', 'memory', 'timeout'].includes(reason) ? reason : 'modelError')
  } finally {
    if (ticket === generation) {
      controller = undefined
      busy(false)
      void refresh()
    }
  }
}
function apply() {
  const rtl = ['ar', 'arz', 'ur'].includes(code)
  document.documentElement.lang = code
  document.documentElement.dir = rtl ? 'rtl' : 'ltr'
  document
    .querySelectorAll<HTMLElement>('[data-t]')
    .forEach((e) => (e.textContent = t(e.dataset.t!)))
  text('language', t('name'))
  dialog.setAttribute('aria-label', t('search'))
  text('privacy', t(desktop ? 'local' : 'privacy'))
  input('search').placeholder = t('search')
  input('search').setAttribute('aria-label', t('search'))
  btn('close').setAttribute('aria-label', t('cancel'))
  input('zoom').setAttribute('aria-label', t('zoom'))
  btn('pdf').setAttribute('aria-label', t('export') + ' PDF')
  btn('json').setAttribute('aria-label', t('export') + ' JSON')
  progress.setAttribute('aria-label', t('analyze'))
  if (!controller) text('status', phase ? (failed ? t('failed') + ' · ' : '') + t(phase) : '')
  if (selected) updateModel()
  render()
}
function options() {
  const q = input('search').value.toLowerCase().trim()
  $('options').replaceChildren()
  for (const [id, d] of Object.entries(dictionary)) {
    const label = new Intl.DisplayNames(['en'], { type: 'language' }).of(id) || id
    if (!(d.name + ' ' + id + ' ' + label).toLowerCase().includes(q)) continue
    const b = document.createElement('button')
    b.lang = id
    b.dir = 'auto'
    b.textContent = d.name
    b.setAttribute('aria-pressed', String(code === id))
    b.onclick = () => {
      code = id
      try {
        localStorage.setItem('ghostlens.locale', id)
      } catch {}
      apply()
      dialog.close()
    }
    $('options').append(b)
  }
}
const dialog = $<HTMLDialogElement>('languages')
$('language').onclick = () => {
  input('search').value = ''
  options()
  dialog.showModal()
  input('search').focus()
}
$('close').onclick = () => dialog.close()
input('search').oninput = options
$('choose').onclick = () => input('file').click()
input('file').onchange = () => choose(input('file').files?.[0])
$('import').onclick = () => input('weights').click()
input('weights').onchange = () => {
  const f = input('weights').files?.[0]
  if (f) void perform(f)
  input('weights').value = ''
}
$('remove').onclick = async () => {
  stop()
  try {
    await remove(kind)
    await refresh()
  } catch {
    fail('quota')
  }
}
$('analyze').onclick = () => perform()
$('cancel').onclick = () => {
  stop()
  void refresh()
  btn('analyze').focus()
}
$('clear').onclick = () => {
  clear()
  btn('choose').focus()
}
input('deep').onchange = stop
input('zoom').oninput = () => {
  const x = Number(input('zoom').value)
  if (x === 1) still.removeAttribute('style')
  else {
    still.style.maxInlineSize = 'none'
    still.style.maxBlockSize = 'none'
    still.style.maxWidth = 'none'
    still.style.maxHeight = 'none'
    still.style.width = x * 100 + '%'
  }
}
const viewport = $('viewport')
viewport.onpointerdown = (e) => {
  if (kind === 'image') viewport.setPointerCapture(e.pointerId)
}
viewport.onpointermove = (e) => {
  if (viewport.hasPointerCapture(e.pointerId)) viewport.scrollBy(-e.movementX, -e.movementY)
}
viewport.tabIndex = 0
window.addEventListener('dragover', (e) => {
  e.preventDefault()
  $('drop').classList.add('dragover')
})
window.addEventListener('dragleave', () => $('drop').classList.remove('dragover'))
window.addEventListener('drop', (e) => {
  e.preventDefault()
  $('drop').classList.remove('dragover')
  if (!dialog.open) void choose(e.dataTransfer?.files[0])
})
window.addEventListener('paste', (e) => {
  if (!dialog.open)
    void choose(Array.from(e.clipboardData?.files || []).find((f) => f.type.startsWith('image/')))
})
window.addEventListener('pagehide', clear)
$('json').onclick = () => {
  if (!result) return
  const a = document.createElement('a')
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(report(result), null, 2)], { type: 'application/json' }),
  )
  a.download = 'GhostLens.json'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
$('pdf').onclick = () => {
  if (!result) return
  const p = report(result)
  text(
    'print',
    [
      'GhostLens',
      p.date,
      p.summary,
      p.model,
      p.revision,
      p.method,
      p.engine,
      p.codec || '',
      fmt(p.score),
      p.interpretation,
      p.credentials,
      p.trustSnapshot,
      p.actions.join(' · '),
      p.limitations,
      t('scope') +
        ' · ' +
        p.width +
        ' × ' +
        p.height +
        (p.durationSeconds ? ' · ' + sec(p.durationSeconds) : '') +
        (p.deep ? ' · ' + t('deep') : ''),
      ...p.samples.map((c) => sec(c.start) + ' – ' + sec(c.end) + '   ' + fmt(c.score)),
    ].join('\n'),
  )
  window.print()
}
window.onafterprint = () => text('print', '')
$('exit').onclick = async () => {
  clear()
  try {
    if (!(await quit()).ok) throw Error()
    document.body.textContent = 'GhostLens · ✓'
  } catch {
    status('failed')
  }
}
document.body.classList.toggle('desktop', desktop)
document.querySelectorAll<HTMLElement>('[data-web]').forEach((e) => (e.hidden = desktop))
show('exit', desktop)
text('edition', desktop ? 'Desktop' : 'Web')
$<HTMLAnchorElement>('notices').href = './notices/NOTICE.txt'
if (!desktop) {
  const link = $<HTMLAnchorElement>('desktop')
  void fetch('./downloads.json', { cache: 'no-store' })
    .then((r) => r.json())
    .then((d) => {
      if (d.windows === true) {
        link.href = './GhostLens-Windows.zip'
        show('desktop')
      }
    })
    .catch(() => {})
}
apply()
