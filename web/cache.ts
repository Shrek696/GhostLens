import registry from '../shared/models.json'
export type Kind = 'image' | 'video'
export const model = (kind: Kind) => registry[kind]
const bucket = () => caches.open('ghostlens-verified-v1')
const key = (kind: Kind) => new URL('./weights/' + model(kind).sha256, location.href).href
const blockSize = 16 * 1024 * 1024
export async function saved(kind: Kind) {
  try {
    return !!(await (await bucket()).match(key(kind)))
  } catch {
    return false
  }
}
export async function remove(kind: Kind) {
  const c = await bucket(),
    prefix = key(kind)
  await Promise.all(
    (await c.keys())
      .filter((k) => k.url === prefix || k.url.startsWith(prefix + '/'))
      .map((k) => c.delete(k)),
  )
}
type Tick = (phase: string, n?: number, total?: number) => void
async function persist(kind: Kind, bytes: Uint8Array<ArrayBuffer>, signal: AbortSignal) {
  const c = await bucket(),
    prefix = key(kind)
  await remove(kind)
  try {
    for (let i = 0; i < bytes.length; i += blockSize) {
      signal.throwIfAborted()
      await c.put(prefix + '/' + i, new Response(bytes.subarray(i, i + blockSize)))
    }
    signal.throwIfAborted()
    await c.put(prefix, new Response('complete-v2'))
  } catch (e) {
    await remove(kind)
    throw e
  }
}
export async function weights(kind: Kind, signal: AbortSignal, tick: Tick, local?: File) {
  const m = model(kind)
  const stored = !local && (await saved(kind))
  if (local && local.size !== m.size) throw Error('integrity')
  tick(stored ? 'verify' : 'download', 0, m.size)
  const bytes = new Uint8Array(m.size)
  try {
    if (stored) {
      const c = await bucket()
      if ((await (await c.match(key(kind)))?.text()) !== 'complete-v2') throw Error('integrity')
      for (let i = 0; i < m.size; i += blockSize) {
        signal.throwIfAborted()
        const block = await (await c.match(key(kind) + '/' + i))?.arrayBuffer()
        if (!block || block.byteLength !== Math.min(blockSize, m.size - i)) throw Error('integrity')
        bytes.set(new Uint8Array(block), i)
        tick('verify', i + block.byteLength, m.size)
      }
    } else {
      const response = local
        ? new Response(local)
        : await fetch('https://huggingface.co/' + m.source + '/resolve/' + m.revision + '/' + m.file, {
            signal,
            credentials: 'omit',
            referrerPolicy: 'no-referrer',
            cache: 'no-store',
          })
      if (!response.ok || !response.body) throw Error('downloadError')
      const reader = response.body.getReader()
      let offset = 0,
        prev = 0
      for (;;) {
        signal.throwIfAborted()
        const { done, value } = await reader.read()
        if (done) break
        if (value.length > bytes.length - offset) {
          await reader.cancel()
          throw Error('integrity')
        }
        bytes.set(value, offset)
        offset += value.length
        if (offset - prev >= 500000 || offset === m.size) {
          tick('download', offset, m.size)
          prev = offset
        }
      }
      if (offset !== m.size) throw Error('integrity')
    }
    tick('verify')
    if (
      Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), (b) =>
        b.toString(16).padStart(2, '0'),
      ).join('') !== m.sha256
    )
      throw Error('integrity')
  } catch (e) {
    if (stored && !signal.aborted) await remove(kind)
    throw e
  }
  signal.throwIfAborted()
  if (!stored)
    try {
      await persist(kind, bytes, signal)
    } catch {
      signal.throwIfAborted()
      tick('quota')
      if (local) throw Error('quota')
    }
  return bytes
}
