import { weights, type Kind } from './cache'
type Tick = (phase: string, n?: number, total?: number) => void
import { image } from './image'
function job(worker: Worker, data: any, signal: AbortSignal, tick: Tick, timeout: number) {
  return new Promise<any>((resolve, reject) => {
    const finish = (reason?: string, value?: any) => {
      worker.terminate()
      clearTimeout(id)
      signal.removeEventListener('abort', cancel)
      reason ? reject(Error(reason)) : resolve(value)
    }
    const cancel = () => finish('cancel')
    const id = setTimeout(() => finish('timeout'), timeout)
    if (signal.aborted) return cancel()
    signal.addEventListener('abort', cancel)
    worker.onerror = (e) => {
      console.warn(e.message)
      finish('modelError')
    }
    worker.onmessage = ({ data: d }) => {
      if (d.phase) tick(d.phase, d.n, d.total)
      else finish(d.error, d)
    }
    worker.postMessage(data, data.bytes instanceof Uint8Array && !data.gpu ? [data.bytes.buffer] : [])
  })
}
export async function analyze(
  file: File,
  kind: Kind,
  signal: AbortSignal,
  tick: Tick,
  allowGPU = true,
) {
  tick('decodeStep')
  const video = kind === 'video'
  const { frames, times, ...media } = video
    ? await job(
        new Worker(new URL('./decoder.ts', import.meta.url), { type: 'module' }),
        file,
        signal,
        tick,
        100000,
      )
    : await image(file)
  signal.throwIfAborted()
  const bytes = await weights(kind, signal, tick)
  const run = (gpu: boolean) =>
    job(
      new Worker(new URL('./infer.ts', import.meta.url), { type: 'module' }),
      { bytes, video, frames, times, gpu },
      signal,
      tick,
      gpu ? 420000 : 1800000,
    )
  tick('probe')
  if (allowGPU && 'gpu' in navigator) {
    try {
      if (await (navigator.gpu as any).requestAdapter()) return { ...media, ...(await run(true)) }
    } catch {
      signal.throwIfAborted()
      tick('fallback')
    }
  }
  return { ...media, ...(await run(false)) }
}
