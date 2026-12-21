import { inspectSize } from './dimensions'
import type { Kind } from './cache'
export async function detect(file: File, desktop: boolean): Promise<{ kind: Kind; file: File }> {
  const b = new Uint8Array(await file.slice(0, 256).arrayBuffer())
  const str = (i: number, n = 4) => String.fromCharCode(...b.slice(i, i + n))
  let mime = ''
  if (b[0] === 255 && b[1] === 216 && b[2] === 255) mime = 'image/jpeg'
  else if (b[0] === 137 && str(1, 3) === 'PNG') mime = 'image/png'
  else if (str(0) === 'RIFF' && str(8) === 'WEBP') mime = 'image/webp'
  else if (str(0) === 'RIFF' && str(8) === 'AVI ') mime = 'video/x-msvideo'
  else if (['MM\0*', 'II*\0'].includes(str(0)) && desktop) mime = 'image/tiff'
  else if (str(4) === 'ftyp') {
    if (['heic', 'heix', 'mif1'].includes(str(8))) throw Error('decode')
    mime = ['avif', 'avis'].includes(str(8))
      ? 'image/avif'
      : str(8) === 'qt  '
        ? 'video/quicktime'
        : 'video/mp4'
  } else if (str(0) === '\x1aE\xdf\xa3')
    mime = str(0, 256).includes('webm') ? 'video/webm' : 'video/x-matroska'
  const kind = mime.startsWith('video') ? 'video' : 'image'
  if (!mime || file.size > (kind === 'image' ? 50 : desktop ? 4096 : 256) * 1048576)
    throw Error('decode')
  if (kind === 'image') await inspectSize(file, mime)
  if (kind === 'image' && 'ImageDecoder' in window) {
    const Decoder = (window as any).ImageDecoder
    if (await Decoder.isTypeSupported(mime)) {
      const decoder = new Decoder({ data: file.stream(), type: mime, preferAnimation: false })
      try {
        await decoder.tracks.ready
        if (decoder.tracks.selectedTrack?.animated) throw Error('decode')
      } finally {
        decoder.close()
      }
    }
  }
  return { kind, file: new File([file], 'media.' + mime.split('/')[1], { type: mime }) }
}
