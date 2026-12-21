// Reject obvious pixel bombs before exposing input to a preview decoder.
// Unsupported or malformed headers never produce a model result.
export async function inspectSize(file: File, mime: string) {
  const header = new Uint8Array(await file.slice(0, 2 * 1024 * 1024).arrayBuffer())
  const view = new DataView(header.buffer)
  const word = (i: number, little = false) => view.getUint16(i, little)
  const dword = (i: number, little = false) => view.getUint32(i, little)
  const tag = (i: number) => String.fromCharCode(...header.subarray(i, i + 4))
  const check = (w: number, h: number) => {
    if (!(
      w > 0 &&
      h > 0 &&
      w * h <= 40000000 &&
      Math.max(w, h) <= 16384 &&
      Math.max(w, h) / Math.min(w, h) <= 128
    ))
      throw Error('decode')
  }
  if (mime === 'image/png') {
    if (tag(12) !== 'IHDR') throw Error('decode')
    check(dword(16), dword(20))
    return
  }
  if (mime === 'image/webp') {
    switch (tag(12)) {
      case 'VP8 ':
        check(word(26, true) & 16383, word(28, true) & 16383)
        return
      case 'VP8L': {
        const v = dword(21, true)
        check(1 + (v & 16383), 1 + ((v >>> 14) & 16383))
        return
      }
      case 'VP8X':
        check(1 + (dword(24, true) & 0xffffff), 1 + word(27, true) + (header[29] << 16))
        return
    }
  }
  if (mime === 'image/jpeg') {
    let i = 2
    while (i + 9 < header.length && header[i] === 255) {
      while (header[i] === 255) i++
      const marker = header[i++],
        len = word(i)
      if (len < 2) break
      if (marker >= 192 && marker <= 207 && ![196, 200, 204].includes(marker)) {
        check(word(i + 5), word(i + 3))
        return
      }
      i += len
    }
  }
  if (mime === 'image/avif') {
    let count = 0
    for (let i = 4; i + 16 <= header.length; i++) {
      if (header[i] === 105 && tag(i) === 'ispe' && dword(i - 4) >= 20) {
        check(dword(i + 8), dword(i + 12))
        count++
      }
    }
    if (count) return
  }
  // TIFF preview is delegated to the bounded desktop decoder.
  if (mime !== 'image/tiff') throw Error('decode')
}
