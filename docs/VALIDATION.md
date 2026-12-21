# Validation

These checks establish that local inference ran on real files. No decision threshold or accuracy rate has been validated for arbitrary media.

| Test | Result |
|---|---|
| Same generated PNG across runtimes | imdet 0.833251 on Edge WebGPU, 0.833252 on WebAssembly and 0.833252 on Windows CPU. Renaming the file left the score unchanged. |
| Web video, Edge | The two [publisher controls](https://huggingface.co/nakas/gpttrace-video-v8/tree/871aa986c6df888d35b6e7747d3d6b5eeac65226/e2e) produced median logits −3.829908 and −3.741700 on WebGPU. All 32 per-frame differences were below 0.02. Single-threaded WASM completed the first clip with a median of −3.829908. |
| Windows temporal path | MARS gave 0.131701 for a moving sequence and 0.215711 for the repeated-frame control. Both branches were active and the 44 padded positions had zero contribution. |
| Variable-rate MOV | Web selected 16 timestamps from the source. Desktop deep analysis selected 96 ordered frames in two windows, with 64 and 32 valid frames respectively. |
| Credentials | 16 Python checks and 14 browser comparisons passed, including a locally trusted issuer, unknown issuer, invalid binding, remote-only manifest and absent credentials. |
| Network | Cold browser requests for the model used GET without a payload. A warm run completed with external HTTPS blocked. Windows ran image and video inference after application restart with external Python socket attempts and browser requests blocked in the test environment. |

A network-disconnected operating system reboot, Firefox video, Desktop GPU, physical screen readers and independent translation review remain unverified. Web requires site resources even when model weights are cached. The browser may not support playback of every codec that the analysis decoder can read.

## Reproduce selected checks

Build Web and set up Windows Desktop as described in the [README](../README.md). Run from the repository root, using the project's Python environment. Browser tests use the installed Edge channel via Playwright. The reference download retrieves about 9.2 MB of test videos and JSON from the pinned GPTTrace repository.

```powershell
.venv\Scripts\python.exe tests\image_reference.py
.venv\Scripts\python.exe tests\engine_proof.py
.venv\Scripts\python.exe tests\timing.py
.venv\Scripts\python.exe tests\references.py
.venv\Scripts\python.exe tests\integrity.py -v
.venv\Scripts\python.exe tests\resources.py -v
.venv\Scripts\python.exe -m unittest -v tests/provenance_test.py
node tests/provenance_browser.mjs
node --experimental-strip-types tests/invalid_results.mjs
```

Start `node web/preview.mjs` in another terminal. The cold video test downloads the model once, about 634 MB. The second clip uses the cache.

```powershell
.venv\Scripts\python.exe tests\fixtures.py
node tests/decoder.mjs http://127.0.0.1:4173/GhostLens/
node tests/series.mjs cold gpttrace-video-v8/testsrc_720p30.mp4 gpttrace-video-v8/noise_360p24.mp4
node tests/locales.mjs
```

The fixture generator creates additional video formats and retrieves two public photos from [scikit-image](https://scikit-image.org/docs/stable/api/skimage.data.html). With Desktop running and idle, use the following commands for the temporal test.

```powershell
$env:TEST_DEEP = '1'
node tests/series.mjs desktop timing.mov
Remove-Item Env:TEST_DEEP
```

The test programs use generated files or documented public controls. Keep personal files out of the test directories. Test-only resource and network guards are excluded from both runtime packages.
