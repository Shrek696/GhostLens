"""Test-only sitecustomize module for a throwaway test interpreter.

Log only event type. Check Python socket attempts in the server and spawned
workers while the browser test blocks external requests separately. No system
settings are changed. This cannot observe all native library or OS networking.
"""
import sys
import os
from pathlib import Path

audit_log = Path(os.environ["GHOSTLENS_AUDIT_DIR"]) / (str(os.getpid()) + ".events")


def log(message):
    with audit_log.open("a", encoding="ascii") as output:
        print(message, file=output)


def audit(event, args):
    if event not in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.bind"):
        return
    address = args[0] if event == "socket.getaddrinfo" else args[-1]
    host = address[0] if isinstance(address, tuple) else address
    if host not in ("127.0.0.1", "::1", "localhost"):
        log("BLOCKED " + event)
        raise PermissionError("Offline test")
    log("LOOPBACK " + event)


sys.addaudithook(audit)
log("ACTIVE")
