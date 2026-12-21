"""Generate test files locally. The two optional public photos are CC0."""

from pathlib import Path
import urllib.request
from PIL import Image, ImageOps
import av, numpy as np

work = Path(".work")
work.mkdir(exist_ok=True)
for i, name in enumerate(("coffee", "chelsea"), 1):
    p = work / (name + ".png")
    if not p.exists():
        urllib.request.urlretrieve(
            "https://raw.githubusercontent.com/scikit-image/scikit-image/v0.24.0/skimage/data/"
            + name
            + ".png",
            p,
        )
    Image.open(p).convert("RGB").save(work / f"camera{i}.jpg", quality=93)
im = Image.open(work / "coffee.png").convert("RGB")
ImageOps.mirror(ImageOps.grayscale(im)).save(work / "edited.jpg", quality=20)
im.save(work / "sample.webp")
im.save(work / "sample.avif")
im.save(work / "sample.tiff")
if Path("docs/screenshots/web-home.png").exists():
    Image.open("docs/screenshots/web-home.png").save(work / "capture.png")
for ext, codec in [
    ("webm", "libvpx-vp9"),
    ("mov", "libx264"),
    ("avi", "mpeg4"),
    ("mkv", "libx264"),
    ("mp4", "libx264"),
]:
    with av.open(str(work / ("bars." + ext)), mode="w") as c:
        v = c.add_stream(codec, rate=24)
        v.width = 180
        v.height = 320
        v.pix_fmt = "yuv420p"
        for i in range(60):
            rgb = np.zeros((320, 180, 3), dtype="uint8")
            rgb[3 * i : 3 * i + 100, 10:146] = [210, 148, 25]
            for pkt in v.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24")):
                c.mux(pkt)
        for pkt in v.encode():
            c.mux(pkt)
