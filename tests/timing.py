"""Create original, rotated H.264 with two frame rates and a nonzero stream start."""
from fractions import Fraction
from pathlib import Path
import json

import av
import numpy as np

work = Path(".work")
work.mkdir(exist_ok=True)
path = work / "timing.mov"
with av.open(str(path), "w") as out:
    video = out.add_stream("libx264", rate=40)
    video.width, video.height, video.pix_fmt = 320, 180, "yuv420p"
    video.time_base = video.codec_context.time_base = Fraction(1, 1000)
    video.set_display_rotation(90)
    t = 2000
    y, x = np.indices((180, 320))
    for i in range(192):
        rgb = np.zeros((180, 320, 3), "uint8")
        rgb[:] = (7, 23, 45)
        rgb[(x - 250 + i) ** 2 + (y - 90) ** 2 < 28**2] = (255, 215, 15)
        rgb[(x - i) ** 2 + (y - 36) ** 2 < 18**2] = (40, 240, 218)
        f = av.VideoFrame.from_ndarray(rgb, format="rgb24")
        f.pts = t
        f.time_base = Fraction(1, 1000)
        t += 25 if i < 96 else 50
        for packet in video.encode(f):
            out.mux(packet)
    for packet in video.encode():
        out.mux(packet)

with av.open(str(path)) as read:
    pts = [float(f.pts * f.time_base) for f in read.decode(video=0)]
    print(len(pts), pts[0], pts[-1], read.duration, read.start_time)
    assert len(pts) == 192 and len({round(b - a, 5) for a, b in zip(pts, pts[1:])}) == 2
    (work / "timing.json").write_text(json.dumps([round(t - pts[0], 6) for t in pts]))
