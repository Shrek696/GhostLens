"""Check the two local deliverables, prepare the static archive, print SHA-256."""
from pathlib import Path
import hashlib
import json
import re
import zipfile

release = Path("release")
desktop = release / "GhostLens-Windows.zip"
site = Path("dist/GhostLens")
web = release / "GhostLens-Web.zip"
assert (site / desktop.name).read_bytes() == desktop.read_bytes()
assert json.loads((site / "downloads.json").read_text()) == {"windows": True}
html = (site / "index.html").read_text(encoding="utf-8")
for match in re.findall(r'(?:src|href)="([^"]+)"',html):
    assert match.startswith("./") and (site / match).is_file()
assert not re.search(r'(localhost|127\.0\.0\.1)',html)
assert not any(f.is_symlink() for f in site.rglob("*"))

with zipfile.ZipFile(desktop) as d:
    assert d.testzip() is None
    names = d.namelist()
    assert "GhostLens/Setup-GhostLens.bat" in names
    assert "GhostLens/Start-GhostLens.bat" in names
    assert not any(n.endswith(("downloads.json", ".wasm", ".zip")) for n in names)
    assert all(d.read(name) == Path(name.split("/",1)[1]).read_bytes() for name in names)

with zipfile.ZipFile(web, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
    for f in sorted(site.rglob("*")):
        if f.is_file():
            assert f.suffix in {".js",".css",".html",".json",".svg",".zip",".txt",".md",".pem",".wasm",""}
            z.write(f,f.relative_to(site).as_posix())
with zipfile.ZipFile(web) as z:
    assert z.testzip() is None
    assert "index.html" in z.namelist()
    assert any("decoder-" in name for name in z.namelist())
    assert any("infer-" in name for name in z.namelist())
for path in [desktop,web]:
    with zipfile.ZipFile(path) as z:
        assert not any(re.search(r'(?i)\.(png|mp4|mov|webm|onnx|pt|safetensors|log|pyc)$|(^|/)(\.git|\.work|\.venv|models)/',name) for name in z.namelist())
    print(path.name,path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())
