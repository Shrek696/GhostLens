from pathlib import Path
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw
from time import perf_counter

t = perf_counter()
pic = Image.new("RGB", (480, 310), "#ffb850")
ImageDraw.Draw(pic).ellipse((75, 15, 330, 260), fill="#1234ab")
Path(".work").mkdir(exist_ok=True)
pic.save(".work/orbit.png")
s = ort.InferenceSession("models/image.onnx", providers=["CPUExecutionProvider"])
for f in [".work/orbit.png", None]:
    p = Image.open(f).convert("RGB") if f else Image.new("RGB", (256, 256), "black")
    w, h = p.size
    scale = 256 / min(w, h)
    p = p.resize((int(scale * w), int(scale * h)), Image.Resampling.BILINEAR)
    x, y = round((p.width - 256) / 2), round((p.height - 256) / 2)
    a = (
        np.asarray(p.crop((x, y, x + 256, y + 256)), dtype=np.float32).transpose(
            2, 0, 1
        )[None]
        / 255
    )
    z = s.run(None, {s.get_inputs()[0].name: a})[0][0]
    print(f, a.shape, a.dtype, z, np.exp(z[0]) / np.exp(z).sum(), perf_counter() - t)
