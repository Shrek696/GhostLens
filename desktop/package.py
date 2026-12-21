"""Build the private Windows archive from an explicit allowlist."""

from pathlib import Path
import zipfile, shutil

root = Path(__file__).resolve().parents[1]
site = root / "dist/GhostLens"
out = root / "release/GhostLens-Windows.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as z:
    for f in (
        "Setup-GhostLens.bat",
        "Start-GhostLens.bat",
        "desktop/server.py",
        "desktop/engine.py",
        "desktop/provenance.py",
        "desktop/setup_models.py",
        "desktop/requirements.txt",
        "shared/models.json",
        "SECURITY.md",
        "THIRD_PARTY_NOTICES.md",
        "LICENSE",
        "WINDOWS.txt",
    ):
        z.write(root / f, "GhostLens/" + f)
    for f in site.rglob("*"):
        if not f.is_file() or f.name == "downloads.json" or f.name.endswith(".zip") or "codec" in f.parts:
            continue
        if f.parent.name == "assets" and f.name.startswith(
            (
                "ort-wasm",
                "analysis-",
                "infer-",
                "provenance-",
                "decoder-",
                "c2pa_bg-",
                "ort.",
            )
        ):
            continue
        z.write(f, "GhostLens/" + f.relative_to(root).as_posix())
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
    assert not any(n.endswith((".onnx", ".mp4", ".pyc", ".log")) for n in z.namelist())
shutil.copyfile(out, site / out.name)
(site / "downloads.json").write_text('{"windows":true}')
print("Verified", out.name, out.stat().st_size)
