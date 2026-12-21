// Isolated negative cases only. Never imported in the production bundle.
import assert from 'node:assert/strict'
globalThis.document = { querySelector: () => null }
const { validate } = await import('../web/client.ts')
const fail = (data, kind, desktop) => assert.throws(() => validate(data, kind, desktop))
for (const value of [undefined, null, {}, { score: 0 }, { score: NaN }, { error: 'decode' }]) {
  for (const kind of ['image', 'video']) for (const local of [false, true]) fail(value, kind, local)
}
const sample = {
  width: 50,
  height: 50,
  method: 'imdet',
  score: 0.5,
  duration: 0,
  clips: [],
  engine: 'WebGPU / ORT',
}
fail(sample, 'image', false)
fail({ ...sample, probe: [0, 0], logits: [0, 0] }, 'image', false)
fail({ ...sample, probe: [1.88607, -1.042896], logits: [1, 0] }, 'image', false)
fail({ ...sample, probe: [1.88607, -1.042896], logits: [NaN, 0] }, 'image', false)
fail(
  {
    ...sample,
    method: 'mars',
    engine: 'ONNX Runtime CPU',
    deep: true,
    duration: 1,
  },
  'video',
  true,
)
const video = {
  ...sample,
  method: 'gpttrace',
  probe: [-3.55314374],
  duration: 2,
}
const frame = {
  thumb: 'data:image/jpeg;base64,AA==',
  start: 0,
  end: 0,
  score: 1,
  times: [0],
}
fail({ ...video, clips: Array(15).fill(frame) }, 'video', false)
fail({ ...video, clips: Array(16).fill(frame) }, 'video', false)
fail({ ...video, score: 1, clips: Array(16).fill({ ...frame, times: [0.5] }) }, 'video', false)
fail({ ...video, score: 1, clips: Array(16).fill({ ...frame, times: [NaN] }) }, 'video', false)
console.log('PASS 33 malformed result contracts')
