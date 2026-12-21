"""Manage the optional loopback search process without inheriting model secrets."""
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

RUNTIME = Path(__file__).resolve().parent / "search-runtime"
BINARY = RUNTIME / "node_modules" / "open-websearch" / "build" / "index.js"


def ready():
    client = HTTPConnection("127.0.0.1", 3210, timeout=0.5)
    try:
        client.request("GET", "/health")
        response = client.getresponse()
        if response.status != 200:
            return False
        data = json.loads(response.read(4096))
        return data.get("status") == "ok" and data.get("data", {}).get("daemon") == "running"
    except (OSError, ValueError, AttributeError, HTTPException):
        return False
    finally:
        client.close()


def requested():
    from dotenv import dotenv_values
    config = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
    get = lambda name, default="": os.environ.get(name, config.get(name) or default)
    return get("FINGRAPH_WEB_SEARCH", "open-websearch") == "open-websearch" and not (
        get("FINGRAPH_AS_OF") or get("FINGRAPH_DEMO_DATE") or get("FINGRAPH_PINNED_AS_OF", "0") != "0"
    )


def install():
    if BINARY.is_file() or ready():
        return
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        return
    subprocess.run([npm, "ci", "--prefix", str(RUNTIME), "--ignore-scripts", "--no-audit",
                    "--no-fund", "--fetch-retries=1", "--fetch-timeout=20000"],
                   check=True, timeout=90)


@contextmanager
def daemon():
    if ready():
        yield True
        return
    process = None
    try:
        node = shutil.which("node")
        if node and BINARY.is_file():
            env = {k: os.environ[k] for k in (
                "PATH", "SystemRoot", "WINDIR", "HOME", "USERPROFILE", "APPDATA",
                "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "LANG"
            ) if k in os.environ}
            env.update(DEFAULT_SEARCH_ENGINE="bing", SEARCH_MODE="request", USE_PROXY="false")
            try:
                process = subprocess.Popen([node, str(BINARY), "serve", "--port", "3210"],
                                           env=env, cwd=RUNTIME, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                # An optional search runtime must not block research-date chat.
                pass
            if process is not None:
                for _ in range(30):
                    if process.poll() is not None or ready():
                        break
                    time.sleep(0.1)
        yield ready()
    finally:
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                # Cleanup races or a stuck optional process must not mask app exit.
                pass


if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["--requested"]:
        raise SystemExit(2)
    raise SystemExit(0 if requested() else 1)
