"""Installer and runtime integrity checks. No executable model repository code."""

import json, shutil, hashlib, sys, urllib.request, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = json.loads((ROOT / "shared/models.json").read_text("utf8"))
MODELS = ROOT / "models"


def valid(path, spec):
    if not path.is_file() or path.stat().st_size != spec["size"]:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == spec["sha256"]


def verify(key, install=False):
    m = REG[key]
    path = MODELS / (key + ".onnx")
    if valid(path, m):
        return
    if not install:
        raise ValueError("Run Setup-GhostLens.bat")
    MODELS.mkdir(exist_ok=True)
    tmp = path.with_suffix(".part")
    url = f"https://huggingface.co/{m['source']}/resolve/{m['revision']}/{m['file']}"
    try:
        for attempt in range(3):
            try:
                print(f"Downloading {m['source']} ({m['size'] / 1e6:.1f} MB)")
                with urllib.request.urlopen(url, timeout=120) as r, tmp.open("wb") as f:
                    if not r.url.startswith("https://"):
                        raise ValueError()
                    while block := r.read(2**20):
                        if f.tell() + len(block) > m["size"]:
                            raise ValueError()
                        f.write(block)
                        print(f"{f.tell() / 1e6:.1f} MB", end="\r")
                if not valid(tmp, m):
                    raise ValueError()
                tmp.replace(path)
                return
            except (OSError, ValueError):
                if attempt == 2:
                    raise
                time.sleep(2)
    finally:
        tmp.unlink(missing_ok=True)


def selftest():
    from engine import analyze
    import av, numpy as np, tempfile, math
    from PIL import Image

    (ROOT / ".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / ".work") as folder:
        pic = str(Path(folder) / "still.png")
        vid = str(Path(folder) / "moving.mp4")
        Image.new("RGB", (256, 256), "black").save(pic)
        with av.open(vid, mode="w") as c:
            stream = c.add_stream("mpeg4", rate=12)
            stream.width = stream.height = 256
            stream.pix_fmt = "yuv420p"
            for i in range(36):
                rgb = np.zeros((256, 256, 3), dtype=np.uint8)
                rgb[40:128, i * 5 : i * 5 + 56, :] = [200, 140, 21]
                for packet in stream.encode(
                    av.VideoFrame.from_ndarray(rgb, format="rgb24")
                ):
                    c.mux(packet)
            for packet in stream.encode():
                c.mux(packet)
        for kind, path in [("image", pic), ("video", vid)]:
            start = time.monotonic()
            result = analyze(
                path, kind, False, lambda a, b: print(kind, a, b, flush=True)
            )
            if not math.isfinite(result["score"]) or not 0 <= result["score"] <= 1:
                raise ValueError("Invalid score")
            if kind == "image" and abs(result["score"] - 0.94926) > 0.001:
                raise ValueError("Image parity")
            if kind == "video" and (not result["clips"] or result["method"] != "mars"):
                raise ValueError("Missing temporal inference")
            print(
                "PASS",
                kind,
                result["score"],
                round(time.monotonic() - start, 2),
                "s",
                flush=True,
            )


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 11) or sys.maxsize < 2**32:
        sys.exit("Install 64-bit Python 3.11 with pip first.")
    if shutil.disk_usage(ROOT).free < 5_000_000_000:
        sys.exit("Free at least 5 GB of disk space.")
    if "--check" not in sys.argv:
        for key in ("image", "mars"):
            verify(key, True)
        print("Running CPU self-tests. Video may take several minutes.", flush=True)
        selftest()
