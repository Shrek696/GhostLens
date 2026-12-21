"""Fetch only the publisher's two controls and JSON references (~9.2 MB)."""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

model = json.loads(Path("shared/models.json").read_text("utf8"))["video"]
out = Path(".work/gpttrace-video-v8")
out.mkdir(parents=True, exist_ok=True)
base = f"https://huggingface.co/{model['source']}/resolve/{model['revision']}/"

for name, size, sha in (
    ("e2e/noise_360p24.mp4", 7178252, "efaffb2480ecb2d1fb5e0d887bcf590309bb468f55dadbac88a6fbad4deee334"),
    ("e2e/testsrc_720p30.mp4", 2006452, "76bd7527ad45338f897f13ddea14045e3a670d3684350e5702085e7bf5afc623"),
    ("e2e/reference.json", 180, None),
    ("parity_frames.json", 832, None),
):
    path = out / Path(name).name
    data = path.read_bytes() if path.exists() else urlopen(base + name, timeout=60).read(size + 1)
    assert len(data) == size
    if sha:
        assert hashlib.sha256(data).hexdigest() == sha
    else:
        json.loads(data)
    if not path.exists():
        path.write_bytes(data)
    print("OK", name, size)
