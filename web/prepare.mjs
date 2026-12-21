import { mkdirSync, copyFileSync } from 'node:fs'
mkdirSync('public/codec', { recursive: true })
for (const ext of ['js', 'wasm'])
  copyFileSync(
    'node_modules/@ffmpeg/core/dist/esm/ffmpeg-core.' + ext,
    'public/codec/ffmpeg-core.' + ext,
  )
