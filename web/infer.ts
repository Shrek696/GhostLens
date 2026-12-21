import type * as Ort from 'onnxruntime-web/webgpu'
const send = (d: unknown) => postMessage(d)
const rgbTensor = (rgb: Uint8Array, video: boolean) => {
  const n = rgb.length / 3,
    a = new Float32Array(rgb.length)
  for (let i = 0; i < n; i++)
    for (let c = 0; c < 3; c++) a[c * n + i] = video ? rgb[i * 3 + c] / 127.5 - 1 : rgb[i * 3 + c] / 255
  return a
}
async function thumbnail(rgb: Uint8Array) {
  const c = new OffscreenCanvas(112, 112),
    ctx = c.getContext('2d')!,
    im = ctx.createImageData(112, 112)
  for (let i = 0; i < 112 * 112; i++) {
    const off = (Math.floor(i / 112) * 4 * 448 + (i % 112) * 4) * 3
    im.data.set(rgb.subarray(off, off + 3), 4 * i)
    im.data[i * 4 + 3] = 255
  }
  ctx.putImageData(im, 0, 0)
  return new FileReaderSync().readAsDataURL(
    await c.convertToBlob({ type: 'image/jpeg', quality: 0.76 }),
  )
}
self.onmessage = async ({ data }) => {
  const { bytes, frames, times, video, gpu } = data
  const size = video ? 448 : 256
  let session: Ort.InferenceSession | undefined
  try {
    const ort = gpu ? await import('onnxruntime-web/webgpu') : await import('onnxruntime-web/wasm')
    ort.env.wasm.numThreads = 1
    ort.env.logLevel = 'error'
    session = await ort.InferenceSession.create(bytes, {
      executionProviders: [gpu ? 'webgpu' : 'wasm'],
      graphOptimizationLevel: video ? 'disabled' : 'all',
      enableMemPattern: false,
    })
    const run = async (x: Float32Array) => {
      const s = session!,
        input = new ort.Tensor('float32', x, [1, 3, size, size])
      const y = (await s.run({ [s.inputNames[0]]: input }))[s.outputNames[0]]
      const z = Array.from(y.data as Float32Array)
      y.dispose()
      input.dispose()
      if (z.length !== (video ? 1 : 2) || !z.every(Number.isFinite)) throw Error('shape')
      return z
    }
    const probe = new Float32Array(3 * size * size)
    if (video) for (let i = 0; i < probe.length; i++) probe[i] = (i % 251) / 125 - 1
    const p = await run(probe)
    if (
      Math.abs(p[0] - (video ? -3.5531437397 : 1.8860703)) > 0.02 ||
      (!video && Math.abs(p[1] + 1.0428964) > 0.02)
    )
      throw Error('probe')
    const engine = gpu ? 'WebGPU / ORT' : 'WASM CPU / ORT'
    send({ phase: 'infer', n: 0, total: frames.length, engine, probe: p })
    const clips = []
    let score: number, logits: number[] | undefined
    if (video) {
      if (frames.length !== 16) throw Error('frames')
      for (let i = 0; i < 16; i++) {
        const [value] = await run(rgbTensor(frames[i], true))
        clips.push({
          start: times[i],
          end: times[i],
          score: value,
          thumb: await thumbnail(frames[i]),
          times: [times[i]],
        })
        send({ phase: 'infer', n: i + 1, total: 16 })
      }
      const z = clips.map((c) => c.score).sort((a, b) => a - b)
      score = (z[7] + z[8]) / 2
    } else {
      logits = await run(rgbTensor(frames[0], false))
      score = 1 / (1 + Math.exp(logits[1] - logits[0]))
    }
    send({ score, clips, logits, method: video ? 'gpttrace' : 'imdet', engine, probe: p })
  } catch (e) {
    console.warn('ORT', String(e).slice(0, 350))
    send({ error: 'modelError' })
  } finally {
    await session?.release()
  }
}
