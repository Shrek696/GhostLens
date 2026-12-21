<p align="center">
  <img src="web/duck.svg" width="230" alt="GhostLens duck wearing sunglasses and looking through a magnifying glass">
</p>

<h1 align="center">GhostLens</h1>
<p align="center"><strong>Can you trust what you see?</strong></p>

GhostLens checks images and videos for signs of AI generation. It shows model scores, signed Content Credentials and technical metadata separately. Your media stays on your device.

**[Build the web app](#web) · [Run on Windows](#windows-desktop) · [See the tests](docs/VALIDATION.md)**

| | Web | Windows Desktop |
|---|---|---|
| Processing | Browser with WebGPU or single-threaded WebAssembly | Local Python service on the CPU |
| Images | imdet PE Tiny | imdet PE Tiny |
| Video | GPTTrace v8 scores 16 selected frames | MARS examines sequences of up to 64 frames per window |
| Model downloads | 12.5 MB for images or 634 MB for video, on demand | About 1.6 GB during setup |
| Offline use | Requires access to the site | Designed to run offline after setup |

## Web

This repository contains source code. To build a local preview, install Node.js 22.16 or compatible, then run these commands from the repository root.

```sh
cd web
npm ci
npm run build
cd ..
node web/preview.mjs
```

Open [the local preview](http://127.0.0.1:4173/GhostLens/) while that command is running. To host the app, serve the contents of `dist/GhostLens/` from an HTTPS project directory. Visitors need no Python installation, account or API key. The browser verifies the selected model before use. You can also import the matching ONNX file.

## Windows Desktop

1. [Download the source ZIP](https://github.com/Shrek696/GhostLens/archive/refs/heads/main.zip) and extract it to a writable folder.
2. Build the interface using the first four commands in the Web section. Desktop serves its own copy of the interface.
3. With 64-bit Python 3.11 and at least 5 GB of free disk space, run `Setup-GhostLens.bat` once while online. It creates a virtual environment, installs locked dependencies, verifies model downloads and runs both models.
4. Run `Start-GhostLens.bat`. The app opens in your browser when the local service is ready. Use **Exit** to stop it.

Video analysis can take several minutes per window on CPU. **Deep analysis** samples up to eight windows. To build a standalone setup ZIP from source, run `python desktop/package.py` after building the web interface. [Instructions for the packaged app](WINDOWS.txt)

## Reading a result

Choose a file and select **Analyze**. Click a video thumbnail to inspect the sampled moment. Save a JSON report or use **PDF** to print locally. Reports omit original media and unsigned metadata. The interface includes [21 languages](docs/LANGUAGES.md).

- Higher scores indicate stronger model signals. Scores can be wrong. A low score does not prove authenticity. Web video uses raw logits and Desktop uses a different scale.
- Web video examines selected frames. It does not evaluate motion. Both editions can miss changes outside the sampled intervals. Audio is excluded.
- A verified [Content Credential](docs/CREDENTIALS.md) tells you what an issuer signed. The depicted event can still be misleading. Missing metadata alone says nothing about AI use.
- Never use a score alone to accuse someone or make a consequential decision.

## Privacy and licensing

No cloud inference or analytics. Model downloads contact Hugging Face and its delivery network, which see normal network information and the requested model. Desktop sends media only to its own loopback service. See [security and privacy](SECURITY.md).

Original code is [MIT licensed](LICENSE) © Shrek696. Model weights are downloaded separately. See [model choices](docs/MODELS.md), the [pinned registry](shared/models.json) and [third-party notices](THIRD_PARTY_NOTICES.md) before redistribution.
