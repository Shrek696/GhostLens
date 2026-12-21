"""Check the running local service using only a synthetic test image."""

import re, uuid, http.client, sys
from pathlib import Path

run = Path(sys.argv[1] if len(sys.argv) > 1 else ".") / ".work/runtime"
port = int((run / "port").read_text())
origin = f"http://127.0.0.1:{port}"


def call(method, path, headers=None, data=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, path, body=data, headers=headers or {})
    r = c.getresponse()
    b = r.read()
    c.close()
    return r.status, b


html = call("GET", "/")[1].decode()
token = re.search('name="ghostlens-desktop" content="([^"]+)', html)[1]
id = str(uuid.uuid4())
headers = {
    "X-GhostLens": token,
    "Origin": origin,
    "X-Kind": "image",
    "X-Job": id,
    "Content-Type": "application/octet-stream",
}
pic = Path(".work/orbit.png").read_bytes()
assert call("GET", "/", {"Host": "example.invalid"})[0] == 403
assert (
    call("POST", "/api/job", dict(headers, Origin="https://example.invalid"), pic)[0]
    == 403
)
assert call("POST", "/api/job", {}, pic)[0] == 403
assert call("POST", "/api/job", headers, b"not media")[0] == 415
assert call("POST", "/api/job", headers, pic)[0] == 200
assert call("POST", "/api/job", headers, pic)[0] == 409
assert call("DELETE", "/api/job/" + id, headers)[0] == 200
assert not list(run.glob("job-*"))
assert call("GET", "/api/job/" + id, headers)[0] == 404
print("PASS Host, Origin, token, invalid input, concurrency, cancel, temporary cleanup")
if "--stop" in sys.argv:
    assert call("POST", "/api/exit", headers)[0] == 200
