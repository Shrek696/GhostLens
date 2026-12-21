"""CC BY 4.0 ShiyumeMeguri, SoraVideo. Fixtures for functional testing only."""

from pathlib import Path
from urllib.request import urlopen
import json, hashlib

repo = "ShiyumeMeguri/SoraVideo"
rev = "122d6155e21537f92d3ff6b6401c8cd62db808a9"
root = Path(".work")
metadata = json.load(
    urlopen(f"https://huggingface.co/api/datasets/{repo}/revision/{rev}?blobs=true")
)
for name, local in [
    ("images/gen_01jxgypj92edrrg8jngsvp1x9a.webp", "ai1.webp"),
    ("images/gen_01jxgyr6s5fsy9m9jzj8708mbf.webp", "ai2.webp"),
    ("videos/gen_01jeyg712efseae4b8p0qkq3rg.mp4", "lounge.mp4"),
]:
    f = next(f for f in metadata["siblings"] if f["rfilename"] == name)
    assert f["size"] < 30e6
    data = urlopen(
        f"https://huggingface.co/datasets/{repo}/resolve/{rev}/{name}"
    ).read()
    assert (
        len(data) == f["size"]
        and hashlib.sha256(data).hexdigest() == f["lfs"]["sha256"]
    )
    (root / local).write_bytes(data)
    print(local, len(data), hashlib.sha256(data).hexdigest())
