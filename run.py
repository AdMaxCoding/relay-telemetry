"""Single-machine launcher. The collector survives a backend interruption."""

import os
import shutil
import signal
import socket
import subprocess as sp
import sys
import time
import urllib.request

from common import API, BIN, ROOT


def build():
    # Runtime images ship only the compiled executable.
    if BIN.exists() and not (ROOT / "collector").exists():
        return
    if BIN.exists() and all(
        f.stat().st_mtime <= BIN.stat().st_mtime
        for f in (ROOT / "collector" / "main.cpp", ROOT / "collector" / "detector.hpp")
    ):
        return
    BIN.parent.mkdir(exist_ok=True)
    command = shutil.which("g++") or shutil.which("clang++")
    if command:
        sp.run(
            [command, "-std=c++20", "-O2", "-pthread", "collector/main.cpp", "-o", BIN], check=True
        )
    elif os.name == "nt" and shutil.which("cl"):
        sp.run(
            [
                "cl",
                "/nologo",
                "/std:c++20",
                "/EHsc",
                "/O2",
                "collector/main.cpp",
                f"/Fe{BIN}",
                "/Fobuild/main.obj",
            ],
            check=True,
        )
    else:
        sys.exit("Install a C++20 compiler or start with docker compose up --build")


def api():
    return sp.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app:app",
            "--host",
            os.getenv("RELAY_BIND", "127.0.0.1"),
            "--port",
            os.getenv("PORT", "8000"),
            "--no-access-log",
            "--log-level",
            "warning",
        ]
    )


def main():
    os.chdir(ROOT)
    build()
    if not (ROOT / "frontend/dist/index.html").exists():
        sp.run(["npm.cmd" if os.name == "nt" else "npm", "ci"], cwd="frontend", check=True)
        sp.run(
            ["npm.cmd" if os.name == "nt" else "npm", "run", "build"], cwd="frontend", check=True
        )
    try:
        with socket.socket() as probe:
            if os.name == "posix":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((os.getenv("RELAY_BIND", "127.0.0.1"), int(os.getenv("PORT", "8000"))))
    except OSError as error:
        sys.exit(f"Cannot use {API}. Stop the other process or change PORT. {error}")
    probe_http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    server = api()
    agent = None
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        for _ in range(120):
            if server.poll() is not None:
                sys.exit("Backend could not start. Check the port and database.")
            try:
                with probe_http.open(API + "/v1/health", timeout=0.5) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.15)
        else:
            sys.exit("Timed out waiting for the API.")
        agent = sp.Popen([sys.executable, "-m", "edge.agent"])
        print(f"\n  Relay is ready at {API}   ·   Ctrl+C to stop\n", flush=True)
        while True:
            time.sleep(0.25)
            if agent.poll() is not None:
                sys.exit("Collector stopped. Inspect the error above.")
            if server.poll() is not None:
                print("Restarting API. Collection continues locally.", flush=True)
                time.sleep(1)
                server = api()
    except KeyboardInterrupt:
        pass
    finally:
        for child in (agent, server):
            if child is not None and child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except sp.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == "__main__":
    main()
