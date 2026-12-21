// Separable RGB bilinear filter with antialiasing and edge renormalisation.
// Match torchvision Resize(256) + CenterCrop(256) on PIL images, including ties-to-even.
function taps(input: number, output: number) {
  const half = (output - 256) / 2
  const start = half % 2 === 0.5 ? Math.floor(half) : Math.round(half)
  const scale = input / output,
    spread = Math.max(scale, 1)
  return Array.from({ length: 256 }, (_, i) => {
    const center = (start + i + 0.5) * scale
    const lo = Math.max(0, Math.floor(center - spread + 0.5)),
      hi = Math.min(input, Math.floor(center + spread + 0.5))
    const weights = Array.from({ length: hi - lo }, (_, k) =>
      Math.max(0, 1 - Math.abs((lo + k + 0.5 - center) / spread)),
    )
    const sum = weights.reduce((a, b) => a + b, 0)
    return { lo, weights: weights.map((w) => Math.round((w / sum) * 4194304)) }
  })
}
export async function image(file: File) {
  const bitmap = await createImageBitmap(file, {
    imageOrientation: 'from-image',
    colorSpaceConversion: 'default',
  })
  try {
    const { width: w, height: h } = bitmap
    if (w * h > 40000000 || Math.max(w, h) > 16384) throw Error('decode')
    const s = 256 / Math.min(w, h)
    const xs = taps(w, Math.floor(w * s + 1e-6)),
      ys = taps(h, Math.floor(h * s + 1e-6))
    const canvas = new OffscreenCanvas(w, h),
      ctx = canvas.getContext('2d', { colorSpace: 'srgb', willReadFrequently: true })!
    ctx.fillStyle = 'white'
    ctx.fillRect(0, 0, w, h)
    ctx.drawImage(bitmap, 0, 0)
    const rgb = new Uint8ClampedArray(256 * 256 * 3),
      rows = new Map<number, Uint8ClampedArray>()
    for (let y = 0; y < 256; y++) {
      const { lo, weights } = ys[y]
      for (const k of rows.keys()) if (k < lo) rows.delete(k)
      const line = new Float64Array(768)
      for (let j = 0; j < weights.length; j++) {
        const ky = j + lo
        let row = rows.get(ky)
        if (!row) {
          row = new Uint8ClampedArray(768)
          const src = ctx.getImageData(0, ky, w, 1).data
          for (let x = 0; x < 256; x++) {
            const tx = xs[x]
            for (let c = 0; c < 3; c++) {
              let v = 2097152
              for (let i = 0; i < tx.weights.length; i++) v += tx.weights[i] * src[(tx.lo + i) * 4 + c]
              row[x * 3 + c] = v >>> 22
            }
          }
          rows.set(ky, row)
        }
        for (let i = 0; i < 768; i++) line[i] += row[i] * weights[j]
      }
      for (let i = 0; i < 768; i++) rgb[768 * y + i] = (line[i] + 2097152) >>> 22
    }
    canvas.width = 1
    return { frames: [new Uint8Array(rgb.buffer)], width: w, height: h, duration: 0 }
  } finally {
    bitmap.close()
  }
}
