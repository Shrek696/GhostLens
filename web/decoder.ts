// Isolated single-thread FFmpeg. File names and options never come from media.
const send = (data: unknown) => postMessage(data)
self.onmessage = async ({ data: file }: { data: File }) => {
  try {
    const url = new URL(/* @vite-ignore */ '../codec/ffmpeg-core.js', import.meta.url).href
    const ff = await (await import(/* @vite-ignore */ url)).default()
    ff.FS.writeFile('input', new Uint8Array(await file.arrayBuffer()))
    const safe = [
      '-protocol_whitelist',
      'file',
      '-format_whitelist',
      'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi',
    ]
    ff.setTimeout(30000)
    // ffprobe can return -1 even on success. Require a fresh, parseable JSON file.
    ff.ffprobe(
      '-v',
      'info',
      ...safe,
      '-select_streams',
      'v:0',
      '-show_entries',
      'stream=width,height,avg_frame_rate,codec_name,duration,start_time:stream_side_data=rotation:format=duration,start_time',
      '-of',
      'json',
      'input',
      '-o',
      'info',
    )
    const info = JSON.parse(ff.FS.readFile('info', { encoding: 'utf8' }))
    const stream = info.streams[0]
    // Older MOV demuxers count a positive empty edit in format.duration.
    // Seek relative to the first presented frame, as on the Desktop timeline.
    const duration =
      +stream.start_time > 0 && +stream.duration > 0 ? +stream.duration : +info.format.duration
    let { width, height } = stream
    if (
      Math.abs(
        stream.side_data_list?.find((d: { rotation?: number }) => typeof d.rotation === 'number')
          ?.rotation,
      ) %
        180 ===
      90
    )
      [width, height] = [height, width]
    if (!(
      duration > 0 &&
      duration <= 14400 &&
      width * height <= 10000000 &&
      Math.max(width, height) / Math.min(width, height) <= 6
    ))
      throw Error()
    const [a, b] = stream.avg_frame_rate.split('/').map(Number),
      fps = a / b || 24
    if (!(fps > 0 && fps <= 240)) throw Error()
    const even = (x: number) => {
      const v = (x * 224) / Math.min(width, height)
      return 2 * (v % 2 === 0.5 ? Math.floor(v) : Math.round(v))
    }
    const w = even(width),
      h = even(height),
      frames: Uint8Array[] = [],
      times: number[] = []
    for (const native of [true, false]) {
      const start = +(Math.max(0, duration - (native ? 8 / fps + 0.1 : 2)) / 2).toFixed(3)
      const source: number[] = [],
        selected: number[] = []
      const checksums: string[] = []
      ff.setLogger(({ message }: { message: string }) => {
        const m = message.match(/pts_time:\s*([-0-9.e+]+)/)
        if (!m || !Number.isFinite(+m[1])) return
        const sum = message.match(/checksum:([0-9A-F]+)/i)?.[1]
        if (!sum) return
        if (message.includes('showinfo@src')) {
          source.push(+m[1])
          checksums.push(sum)
        } else if (message.includes('showinfo@chosen')) {
          const t = +m[1],
            candidates = source.map((v, i) => ({ v, i })).filter(({ i }) => checksums[i] === sum)
          if (!candidates.length) throw Error()
          const frame = native
            ? candidates.find(({ v }) => Math.abs(v - t) < 0.0001)
            : (candidates.filter(({ v }) => Math.round(v * 4) <= Math.round(t * 4)).at(-1) ??
              candidates[0])
          if (!frame) throw Error()
          selected.push(frame.v)
        }
      })
      ff.reset()
      ff.setTimeout(45000)
      if (
        ff.exec(
          '-v',
          'info',
          '-hide_banner',
          '-xerror',
          '-ss',
          String(start),
          ...safe,
          '-i',
          'input',
          '-map',
          '0:v:0',
          '-an',
          '-sn',
          '-dn',
          '-vf',
          'showinfo@src,' + (native ? '' : 'fps=4,') + 'showinfo@chosen,scale=' + w + ':' + h,
          // Keep the native pass in presentation order even when the frame rate varies.
          '-vsync',
          '0',
          '-frames:v',
          '8',
          '-f',
          'rawvideo',
          '-pix_fmt',
          'rgb24',
          'raw',
        )
      )
        throw Error()
      const rgb: Uint8Array = ff.FS.readFile('raw'),
        stride = w * h * 3,
        count = rgb.length / stride
      if (!Number.isInteger(count) || !count || !source.length) throw Error()
      for (let i = 0; i < 8; i++) {
        const n = Math.min(count - 1, i)
        const pts = selected[n]
        if (!Number.isFinite(pts) || start + pts > duration + 0.1) throw Error()
        times.push(Math.max(0, start + pts))
        const out = new Uint8Array(448 * 448 * 3)
        for (let y = 0; y < 448; y++) {
          const off = n * stride + ((y + (h - 448) / 2) * w + (w - 448) / 2) * 3
          out.set(rgb.subarray(off, off + 1344), y * 1344)
        }
        frames.push(out)
      }
      ff.FS.unlink('raw')
    }
    send({
      frames,
      times,
      width,
      height,
      duration,
      codec: String(stream.codec_name).slice(0, 20),
    })
  } catch (e) {
    send({ error: 'decode' })
  }
}
export {}
