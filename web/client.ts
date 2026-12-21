import type { Kind } from './cache'
import type { Evidence } from './provenance'
export type Clip = {
  start: number
  end: number
  score: number
  thumb: string
  times: number[]
}
export type Result = {
  method: 'imdet' | 'mars' | 'gpttrace'
  engine: string
  score: number
  width: number
  height: number
  duration: number
  clips: Clip[]
  probe?: number[]
  logits?: number[]
  codec?: string
  deep?: boolean
  evidence: Evidence
}
type Tick = (phase: string, n?: number, total?: number) => void
const token = document.querySelector<HTMLMetaElement>('meta[name=ghostlens-desktop]')?.content
export const desktop = !!token
const auth = { 'X-GhostLens': token || '' }
export const quit = () => fetch('./api/exit', { method: 'POST', headers: auth })
async function local(file: File, kind: Kind, deep: boolean, signal: AbortSignal, tick: Tick) {
  const endpoint = './api/job'
  const id = crypto.randomUUID()
  const url = endpoint + '/' + id
  const cancel = () => {
    void fetch(url, { method: 'DELETE', headers: auth, keepalive: true }).catch(() => {})
  }
  signal.addEventListener('abort', cancel, { once: true })
  try {
    tick('decodeStep')
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: {
        ...auth,
        'X-Job': id,
        'X-Kind': kind,
        'X-Deep': deep ? '1' : '0',
        'Content-Type': 'application/octet-stream',
      },
      body: file,
      signal,
    })
    if (response.status === 409) throw Error('busy')
    if (response.status === 413) throw Error('quota')
    if (!response.ok || (await response.json()).id !== id) throw Error('decode')
    while (!signal.aborted) {
      await new Promise((resolve) => setTimeout(resolve, 450))
      const r = await fetch(url, { headers: auth, signal, cache: 'no-store' })
      if (!r.ok) throw Error('modelError')
      const v = await r.json()
      if (v.error) throw Error(v.error)
      if (v.result) return v.result
      tick(v.phase, v.n, v.total)
    }
    throw Error('cancel')
  } catch (e) {
    cancel()
    throw e
  } finally {
    signal.removeEventListener('abort', cancel)
  }
}
export function validate(r: Result, kind: Kind, isDesktop: boolean) {
  const bad = () => {
    throw Error('modelError')
  }
  const video = kind === 'video',
    method = !video ? 'imdet' : isDesktop ? 'mars' : 'gpttrace'
  if (
    !r ||
    r.method !== method ||
    !r.engine ||
    !Number.isFinite(r.score) ||
    ![r.width, r.height].every((v) => Number.isSafeInteger(v) && v > 0) ||
    !Array.isArray(r.clips)
  )
    bad()
  if (method !== 'gpttrace' && (r.score < 0 || r.score > 1)) bad()
  if (isDesktop) {
    if (r.engine !== 'ONNX Runtime CPU' || typeof r.deep !== 'boolean') bad()
  } else {
    const expected = video ? [-3.5531437397] : [1.8860703, -1.0428964]
    if (
      !['WebGPU / ORT', 'WASM CPU / ORT'].includes(r.engine) ||
      !Array.isArray(r.probe) ||
      r.probe.length !== expected.length ||
      !r.probe.every((v, i) => Number.isFinite(v) && Math.abs(v - expected[i]) <= 0.02)
    )
      bad()
  }
  if (!video) {
    if (r.clips.length || r.duration !== 0) bad()
    if (
      !isDesktop &&
      (r.logits?.length !== 2 ||
        !r.logits.every(Number.isFinite) ||
        Math.abs(1 / (1 + Math.exp(r.logits[1] - r.logits[0])) - r.score) > 1e-6)
    )
      bad()
  } else {
    if (
      !Number.isFinite(r.duration) ||
      r.duration <= 0 ||
      (isDesktop ? !r.clips.length || r.clips.length > 8 : r.clips.length !== 16)
    )
      bad()
    for (const c of r.clips) {
      if (
        ![c.start, c.end, c.score].every(Number.isFinite) ||
        c.start < 0 ||
        c.end < c.start ||
        c.end > r.duration + 0.1 ||
        !c.thumb.startsWith('data:image/jpeg;base64,') ||
        !Array.isArray(c.times) ||
        !c.times.length ||
        !c.times.every(Number.isFinite)
      )
        bad()
      if (
        c.times[0] !== c.start ||
        c.times.at(-1) !== c.end ||
        c.times.some((v, i) => i > 0 && v < c.times[i - 1])
      )
        bad()
      if (isDesktop) {
        if (c.score < 0 || c.score > 1 || c.times.length > 64) bad()
        if (r.clips.length === 1 && c.times.length < 2) bad()
      } else if (c.times.length !== 1) bad()
    }
    const scores = r.clips.map((c) => c.score).sort((a, b) => a - b)
    const expected = isDesktop
      ? scores.reduce((a, b) => a + b) / scores.length
      : (scores[7] + scores[8]) / 2
    if (Math.abs(expected - r.score) > 1e-6) bad()
  }
  return r
}
export async function run(
  file: File,
  kind: Kind,
  deep: boolean,
  signal: AbortSignal,
  tick: Tick,
): Promise<Result> {
  let r: Result
  if (desktop) {
    r = await local(file, kind, deep, signal, tick)
    if (r.deep !== deep) throw Error('modelError')
  } else {
    const { analyze } = await import('./analysis')
    r = validate(await analyze(file, kind, signal, tick), kind, false)
    signal.throwIfAborted()
    tick('credentials')
    const { inspect, disposeProvenance } = await import('./provenance')
    try {
      r.evidence = await inspect(file)
    } catch {
      r.evidence = {
        state: 'incomplete',
        ai: false,
        actions: [],
        metadata: {},
      }
    } finally {
      disposeProvenance()
    }
  }
  signal.throwIfAborted()
  if (r.evidence.state !== 'trusted') r.evidence.ai = false
  return validate(r, kind, desktop)
}
