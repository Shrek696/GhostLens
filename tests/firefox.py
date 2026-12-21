"""Local native Firefox smoke via a private geckodriver. No personal profile."""

from pathlib import Path
import subprocess as sp, time, requests, socket

s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
exe = Path(".work/driver/geckodriver.exe")
driver = sp.Popen(
    [
        str(exe),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--profile-root",
        str(Path(".work").resolve()),
    ],
    stdout=sp.DEVNULL,
    stderr=sp.DEVNULL,
    creationflags=sp.CREATE_NO_WINDOW,
)
base = f"http://127.0.0.1:{port}"
client = requests.Session()
client.trust_env = False


def post(url, body):
    r = client.post(base + url, json=body, timeout=80)
    if not r.ok:
        raise ValueError(r.json()["value"].get("error"))
    return r.json()["value"]


def run(script):
    return post("/execute/sync", {"script": script, "args": []})


def elem(name):
    return next(
        iter(post("/element", {"using": "css selector", "value": "#" + name}).values())
    )


def click(name):
    post("/element/" + elem(name) + "/click", {})


try:
    time.sleep(2)
    response = post(
        "/session",
        {
            "capabilities": {
                "alwaysMatch": {
                    "browserName": "firefox",
                    "moz:firefoxOptions": {"args": ["-headless"]},
                }
            }
        },
    )
    base += "/session/" + response["sessionId"]
    print("Firefox", response["capabilities"]["browserVersion"], flush=True)
    post("/url", {"url": "http://127.0.0.1:4173/GhostLens/"})
    for i in range(2):
        path = str(Path(".work/orbit.png").resolve())
        post("/element/" + elem("file") + "/value", {"text": path})
        time.sleep(1)
        click("analyze")
        for _ in range(120):
            time.sleep(1)
            if run("return document.getElementById('progress').hidden"):
                break
        print(
            run(
                "return ['status','score','metadata'].map(id=>document.getElementById(id).textContent.slice(0,125))"
            ),
            flush=True,
        )
        assert (
            abs(
                float(run("return document.getElementById('score').textContent"))
                - 0.83325
            )
            < 0.001
        )
        click("clear")
    print("PASS cold + warm image")
finally:
    if "/session/" in base:
        try:
            client.delete(base, timeout=10)
        except requests.RequestException:
            pass
    driver.terminate()
    driver.wait()
