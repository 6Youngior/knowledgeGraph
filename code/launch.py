"""First-run launcher for ZIP downloads; requires only Python for demo."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import venv

import search_daemon

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
LOCK = ROOT / "code" / "requirements-lock.txt"
AGENT_REQUIREMENTS = ROOT / "code" / "requirements-agent.txt"
AGENT = ROOT / "code" / "agent"
PI_CLI = AGENT / "node_modules" / "@earendil-works" / "pi-coding-agent" / "dist" / "bundle" / "cli.js"


def run(args, *, env=None):
    subprocess.run([str(x) for x in args], cwd=ROOT, env=env, check=True)


def install_python(mode):
    if not PYTHON.is_file():
        print("Creating the project Python environment...", flush=True)
        venv.EnvBuilder(with_pip=True).create(ENV)
    files = [LOCK] + ([AGENT_REQUIREMENTS] if mode == "chat" else [])
    fingerprint = sha256(b"\n".join(p.read_bytes() for p in files)).hexdigest()
    stamp = ENV / ("fingragh-" + mode + ".txt")
    if not stamp.is_file() or stamp.read_text(encoding="ascii").strip() != fingerprint:
        print("Installing locked Python dependencies (first launch or changed version)...", flush=True)
        cmd = [PYTHON, "-m", "pip", "install", "--disable-pip-version-check"]
        for file in files:
            cmd.extend(["-r", file])
        run(cmd)
        run([PYTHON, "-m", "pip", "check"])
        stamp.write_text(fingerprint, encoding="ascii")


def install_pi():
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not node or not npm:
        raise ValueError("Chat requires Node.js 22.19+ and npm. Demo works without Node.js.")
    version = subprocess.check_output([node, "--version"], text=True, timeout=10).strip()
    match = re.fullmatch(r"v(\d+)\.(\d+)\.\d+.*", version)
    if not match or tuple(map(int, match.groups())) < (22, 19):
        raise ValueError(f"Chat requires Node.js 22.19+; found {version}.")
    digest = sha256((AGENT / "package-lock.json").read_bytes()).hexdigest()
    stamp = AGENT / "node_modules" / ".fingragh-lock.txt"
    if not PI_CLI.is_file() or not stamp.is_file() or stamp.read_text(encoding="ascii").strip() != digest:
        print("Installing the locked Pi runtime (first chat launch or changed version)...", flush=True)
        run([npm, "ci", "--prefix", AGENT, "--no-fund", "--no-audit"])
        if not PI_CLI.is_file():
            raise ValueError("npm finished without installing the required Pi runtime.")
        stamp.write_text(digest, encoding="ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("demo", "chat"), default="demo", nargs="?")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--check", action="store_true", help="Install and check without starting the site or calling a model.")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Install Python 3.11 or later, then launch the project again.")
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    is_chat = args.mode == "chat"
    env = {**os.environ, "FINGRAPH_OFFLINE": "0" if is_chat else "1",
           "FINGRAPH_WEB_CHAT": "1" if is_chat else "0", "FINGRAPH_PORT": str(args.port)}
    try:
        install_python(args.mode)
        if is_chat:
            config_check = (
                "from dotenv import load_dotenv; import os,sys; load_dotenv('.env'); "
                "ok=bool(os.getenv('LLM_API_KEY','').strip() and os.getenv('LLM_MODEL','').strip()); "
                "print('Configure your own model in .env (see .env.example) before starting chat.' if not ok else 'Model settings found.'); "
                "sys.exit(0 if ok else 2)"
            )
            run([PYTHON, "-c", config_check], env=env)
            install_pi()
            check_pi = (
                "import sys; sys.path.insert(0, 'code'); from dotenv import load_dotenv; "
                "load_dotenv('.env'); from pi_worker import PiWorker; s=PiWorker.status(); "
                "print(s['reason']); sys.exit(0 if s['available'] else 2)"
            )
            run([PYTHON, "-c", check_pi], env=env)
        run([PYTHON, ROOT / "code" / "check_demo_install.py", "--port", args.port], env=env)
        if args.check:
            return 0
        requested = False
        if is_chat:
            try:
                requested = subprocess.run(
                    [str(PYTHON), str(ROOT / "code" / "search_daemon.py"), "--requested"],
                    cwd=ROOT, env=env, timeout=10
                ).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                print("Today search could not be checked; research-date chat is unaffected.", file=sys.stderr)
        if requested:
            try:
                search_daemon.install()
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                print("Open WebSearch could not install. Research-date chat is still available.", file=sys.stderr)
        url = f"http://127.0.0.1:{args.port}/chat"
        print(f"Open {url}  (Ctrl+C to stop)", flush=True)
        with (search_daemon.daemon() if requested else nullcontext(False)) as search_ready:
            if not search_ready:
                env["FINGRAPH_WEB_SEARCH"] = "off"
                if requested:
                    print("Today search is unavailable; research-date chat is unaffected.", file=sys.stderr)
            run([PYTHON, ROOT / "code" / "app.py"], env=env)
        return 0
    except KeyboardInterrupt:
        return 0
    except subprocess.CalledProcessError as exc:
        print("Startup stopped at the failed step above. No global settings were changed.", file=sys.stderr)
        return exc.returncode or 1
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"Could not start FinGraghAgent: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
