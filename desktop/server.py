"""Local-only app. One disposable process and private temporary directory per job."""

from __future__ import annotations
import asyncio, json, multiprocessing as mp, os, secrets, shutil, socket, sys
import tempfile, time, urllib.request, webbrowser
from pathlib import Path
from contextlib import asynccontextmanager
import psutil, uvicorn
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from setup_models import ROOT, verify

SITE = ROOT / "dist" / "GhostLens"
RUN = ROOT / ".work" / "runtime"
TOKEN = secrets.token_urlsafe(32)
HOST = "127.0.0.1"
job = None
origin = ""
server = None
MAX_VIDEO = 4 * 1024**3
MAX_IMAGE = 50 * 1024**2


def file_type(header):
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header.startswith((b"MM\x00*", b"II*\x00")):
        return "tiff"
    if header.startswith(b"RIFF"):
        return {b"WEBP": "webp", b"AVI ": "avi"}.get(header[8:12])
    if header[4:8] == b"ftyp":
        if header[8:12] in (b"avif", b"avis"):
            return "avif"
        if header[8:12] in (b"heic", b"heix", b"mif1"):
            return None
        return "mov" if header[8:12] == b"qt  " else "mp4"
    if header.startswith(b"\x1aE\xdf\xa3"):
        return "webm" if b"webm" in header else "mkv"
    return None


def worker(path, kind, deep, send):
    try:
        # A terminated parent must not leave the CPU worker running.
        import threading

        parent = mp.parent_process()

        def guard():
            parent.join()
            os._exit(1)

        threading.Thread(target=guard, daemon=True).start()
        from engine import analyze
        from provenance import inspect

        verify("image" if kind == "image" else "mars")
        send.send({"phase": "credentials"})
        try:
            evidence = inspect(path)
        except Exception:
            evidence = dict(state="incomplete", ai=False, actions=[], metadata={})
        if evidence["state"] != "trusted":
            evidence["ai"] = False
        send.send({"phase": "infer"})
        result = analyze(
            path,
            kind,
            deep,
            lambda n, total: send.send(dict(phase="infer", n=n, total=total)),
        )
        result.update(evidence=evidence, engine="ONNX Runtime CPU", deep=deep)
        json.dumps(result, allow_nan=False)
        send.send({"result": result})
    except Exception as e:
        print("Analysis failed", type(e).__name__, flush=True)
        send.send({"error": "modelError"})
    finally:
        send.close()


def discard(j):
    global job
    if not j:
        return
    p = j.get("process")
    if p is not None:
        if p.is_alive():
            p.terminate()
        p.join(3)
        if p.is_alive():
            p.kill()
            p.join()
        p.close()
        j["pipe"].close()
        j["process"] = None
    shutil.rmtree(j["dir"], ignore_errors=True)
    if j is job:
        job = None


async def monitor():
    while True:
        await asyncio.sleep(0.5)
        j = job
        if not j:
            continue
        p = j.get("process")
        if not p:
            if time.monotonic() - j["last"] > 120:
                discard(j)
            continue
        pipe = j["pipe"]
        while pipe.poll():
            try:
                msg = pipe.recv()
            except EOFError:
                break
            j["status"] = msg
            if "error" in msg or "result" in msg:
                break
        end = any(k in j["status"] for k in ("result", "error"))
        ram = psutil.virtual_memory().available < 400_000_000
        limited = ram or time.monotonic() - j["start"] > 7200
        if limited or not p.is_alive() or end or time.monotonic() - j["last"] > 120:
            if not end:
                j["status"] = {
                    "error": "memory" if ram else "timeout" if limited else "modelError"
                }
            discard(j)
            # Retain only the terminal response until its next authenticated poll.
            keep(j)


def keep(j):
    global job
    job = j


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(monitor())

    async def ready():
        while not server.started:
            await asyncio.sleep(0.05)
        (RUN / "port").write_text(origin.rsplit(":", 1)[1])
        print("GhostLens ready", origin, flush=True)
        if not os.getenv("GHOSTLENS_TEST"):
            webbrowser.open(origin)

    asyncio.create_task(ready())
    try:
        yield
    finally:
        task.cancel()
        discard(job)
        (RUN / "port").unlink(missing_ok=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(req: Request, call_next):
    h = req.headers
    if (
        h.get("host") != origin[7:]
        or h.get("origin", origin) != origin
        or h.get("sec-fetch-site", "none") not in ("same-origin", "none")
    ):
        return Response(status_code=403)
    if req.url.path.startswith("/api/"):
        if not secrets.compare_digest(
            h.get("x-ghostlens", "").encode(), TOKEN.encode()
        ) or (req.method != "GET" and h.get("origin") != origin):
            return Response(status_code=403)
    r = await call_next(req)
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; connect-src 'self' blob:; img-src 'self' blob: data:; media-src blob:; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
        }
    )
    return r


@app.get("/")
async def index():
    return HTMLResponse(
        (SITE / "index.html")
        .read_text("utf8")
        .replace("<head>", f'<head><meta name="ghostlens-desktop" content="{TOKEN}">')
    )


@app.get("/health")
async def health():
    return {"service": "GhostLens"}


@app.post("/api/job")
async def submit(req: Request):
    global job
    if job:
        raise HTTPException(409)
    if req.headers.get("content-type", "") != "application/octet-stream":
        raise HTTPException(415)
    kind = req.headers.get("x-kind")
    if kind not in ("image", "video"):
        raise HTTPException(400)
    try:
        size = int(req.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(400)
    if (
        not 0 < size <= (MAX_IMAGE if kind == "image" else MAX_VIDEO)
        or size + 1_000_000_000 > shutil.disk_usage(RUN).free
    ):
        raise HTTPException(413)
    import re

    key = req.headers.get("x-job", "")
    if not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", key):
        raise HTTPException(400)
    j = job = dict(
        id=key,
        dir=Path(tempfile.mkdtemp(dir=RUN, prefix="job-")),
        last=time.monotonic(),
        status={"phase": "verify"},
    )
    try:
        raw = j["dir"] / "media"
        with raw.open("xb") as f:
            async with asyncio.timeout(120):
                async for block in req.stream():
                    if job is not j or f.tell() + len(block) > size:
                        raise HTTPException(400)
                    f.write(block)
        with raw.open("rb") as f:
            ext = file_type(f.read(256))
        if (
            not ext
            or (kind == "image") != (ext in ("png", "jpg", "tiff", "webp", "avif"))
            or raw.stat().st_size != size
        ):
            raise HTTPException(415)
        path = raw.with_suffix("." + ext)
        raw.rename(path)
        recv, send = mp.Pipe(False)
        proc = mp.Process(
            target=worker,
            args=(str(path), kind, req.headers.get("x-deep") == "1", send),
            daemon=True,
        )
        try:
            proc.start()
        except BaseException:
            recv.close()
            raise
        finally:
            send.close()
        j.update(process=proc, pipe=recv, last=time.monotonic(), start=time.monotonic())
        return {"id": j["id"]}
    except BaseException:
        discard(j)
        raise


@app.get("/api/job/{key}")
async def status(key: str):
    if not job or job["id"] != key:
        raise HTTPException(404)
    job["last"] = time.monotonic()
    value = job["status"]
    if "result" in value or "error" in value:
        discard(job)
    return value


@app.delete("/api/job/{key}")
async def cancel(key: str):
    if job and job["id"] == key:
        discard(job)
    return {}


@app.post("/api/exit")
async def shutdown():
    discard(job)
    server.should_exit = True
    return {}


for name in ["assets", "trust", "icons", "notices"]:
    if (SITE / name).is_dir():
        app.mount("/" + name, StaticFiles(directory=SITE / name))


def main():
    global origin, server
    import msvcrt

    RUN.mkdir(parents=True, exist_ok=True)
    lock = (RUN / "instance").open("a+b")
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(120):
            try:
                port = int((RUN / "port").read_text())
                if not 1024 <= port <= 65535:
                    raise ValueError()
                url = f"http://{HOST}:{port}"
                with opener.open(url + "/health", timeout=0.5) as r:
                    if json.load(r) != {"service": "GhostLens"}:
                        raise ValueError()
                print("Already running", url)
                if not os.getenv("GHOSTLENS_TEST"):
                    webbrowser.open(url)
                return
            except (OSError, ValueError):
                time.sleep(0.25)
        sys.exit("Another instance is still starting. Try again.")
    (RUN / "port").unlink(missing_ok=True)
    for d in RUN.glob("job-*"):
        if d.is_dir() and not d.is_symlink():
            shutil.rmtree(d)
    if not (SITE / "index.html").is_file():
        sys.exit("Static assets missing")
    for key in ("image", "mars"):
        verify(key)
    sock = socket.socket()
    sock.bind((HOST, 0))
    origin = f"http://{HOST}:{sock.getsockname()[1]}"
    config = uvicorn.Config(
        app,
        host=HOST,
        port=sock.getsockname()[1],
        proxy_headers=False,
        access_log=False,
        log_level="warning",
        ws="none",
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    server.run(sockets=[sock])


if __name__ == "__main__":
    main()
