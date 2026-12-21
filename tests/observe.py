"""Run one private UI test and sample only its local Python service's IP sockets.

Requires a test server started from the named extraction directory. This is a
point-in-time observation and cannot rule out very short connections.
"""
from pathlib import Path
import ipaddress
import os
import psutil
import subprocess
import sys
import time

folder = Path(sys.argv[1]).resolve()
portpath = folder / ".work/runtime/port"
port = int(portpath.read_text())
# Use the known service's console PID, not a system-wide process inventory.
console = psutil.Process(int(sys.argv[2]))
assert any(str(p.exe()).lower().endswith("python.exe") for p in console.children(recursive=True))
env = dict(os.environ, GHOSTLENS_PORT_FILE=str(portpath))
external = set()
polls = 0
local = set()
processes = set()
with subprocess.Popen(
    ["node", "tests/series.mjs", "desktop", sys.argv[3]], env=env
) as child:
    while child.poll() is None:
        for proc in console.children(recursive=True):
            try:
                if proc.name().lower() != "python.exe":
                    continue
                processes.add(proc.pid)
                for conn in proc.net_connections(kind="inet"):
                    if conn.raddr:
                        addr = ipaddress.ip_address(conn.raddr.ip)
                        if addr.is_loopback:
                            local.add(proc.pid)
                        else:
                            external.add(conn.raddr.ip)
                polls += 1
            except psutil.NoSuchProcess:
                pass
        time.sleep(1.0)
print("Python socket samples", polls, "processes", len(processes),
      "loopback peers seen",len(local),"external peers", len(external),flush=True)
assert child.returncode == 0 and not external and polls > 0 and local
