"""Check only project source, never inspect user libraries or browsers."""
from pathlib import Path
import re
import subprocess

files = subprocess.check_output(
    ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
).decode().split("\0")
paths = {Path(p) for p in files if p}
assert not any({".work", ".venv", "dist", "release", "node_modules", "models"} & set(p.parts)
               for p in paths)
for path in sorted(paths):
    assert not path.is_symlink() and path.is_file()
    assert path.suffix not in {".onnx", ".safetensors", ".mp4", ".mov", ".webm", ".zip", ".jpg"}
    if path.suffix == ".png":
        assert path.parent == Path("docs/screenshots")
        continue
    text = path.read_text("utf8")
    if re.search(r"(?i)(?:[A-Z]:[\\/]+Users[\\/]+(?=[^\s\\/])(?!Alice(?:[\\/]|$))|/home/[a-z_][\w.-]*/|-----BEGIN [A-Z ]*PRIVATE KEY|hf_[A-Za-z0-9]{28,}|gh[pousr]_[a-zA-Z0-9]{30,})", text):
        print("Review possible private material",path)
        raise AssertionError()
    if path.suffix == ".md" and not path.is_relative_to(Path("web/public/notices")):
        for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
            if "://" in link or link.startswith("#"):
                continue
            target = (path.parent / link.split("#")[0]).resolve()
            assert target.is_relative_to(Path.cwd().resolve()) and target.exists(), (str(path),link)
print("PASS",len(paths),"project files, path and token patterns, local Markdown links")
