"""Take down the API, terminate the collector offline, restart and verify every queued ID."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run import build  # noqa: E402


def wait_for(fn, seconds=12):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if value := fn():
                return value
        except (httpx.HTTPError, sqlite3.OperationalError):
            pass
        time.sleep(0.09)
    raise AssertionError(f"Timed out waiting for {fn}")


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def exercise(home):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        k: v for k, v in os.environ.items() if not k.startswith("RELAY_") and k != "DATABASE_URL"
    }
    env.update(RELAY_DATA=str(home), PORT=str(port), PYTHONUTF8="1")

    def start(module, *args):
        return subprocess.Popen([sys.executable, "-m", module, *args], env=env, cwd=ROOT)

    web_args = [
        "uvicorn",
        "backend.app:app",
        "--port",
        str(port),
        "--log-level",
        "warning",
        "--no-access-log",
    ]

    def unsent():
        db = sqlite3.connect(home / "edge.sqlite")
        try:
            return [json.loads(body) for (body,) in db.execute("SELECT payload FROM pending")]
        finally:
            db.close()

    def identity(r):
        return (r["source_id"], r["run_id"], r["seq"])

    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=2, trust_env=False) as client:

        def get(path):
            return client.get("/v1/" + path).raise_for_status().json()

        def post(path, body):
            return client.post("/v1/" + path, json=body).raise_for_status().json()

        agent = api = None
        try:
            api = start(*web_args)
            wait_for(lambda: get("health")["ok"])
            assert "Relay" in client.get("/").raise_for_status().text
            agent = start("edge.agent")
            wait_for(lambda: get("status")["online"])
            wait_for(
                lambda: all(
                    get(f"history?source={source}")
                    for source in ["vehicle-01", "host-01", "server-01"]
                )
            )
            key = post("recordings", {"active": True})["id"]
            time.sleep(0.45)
            post("control", {"loss": True})
            wait_for(lambda: get("incidents"))
            time.sleep(0.60)
            post("control", {"loss": False})
            wait_for(lambda: get("incidents")[0]["ended_at"])
            post("recordings", {"active": False})
            replay = get(f"recordings/{key}?timeout=6000")
            assert [e["opened"] for e in replay["baseline"]["events"]] == [True, False]
            assert replay["candidate"]["events"] == []
            print("Recorded, detected and replayed a real-time simulated outage.")
            post("control", {"pause": True})
            wait_for(lambda: get("status")["queued"] >= 20)
            post("control", {"pause": False})
            wait_for(lambda: get("status")["queued"] < 10)
            stop(api)
            before = len(unsent())
            wait_for(lambda: len(unsent()) > before + 45)
            agent.kill()
            agent.wait()
            pending = unsent()
            expected = {identity(r) for r in pending if "seq" in r}
            assert len(expected) > 40
            api = start(*web_args)
            wait_for(lambda: get("health")["ok"])
            agent = start("edge.agent")

            def delivered():
                rows = get("history")
                seen = [identity(r) for r in rows]
                return expected.issubset(seen) and len(seen) == len(set(seen))

            wait_for(delivered)
            state = get("status")
            assert state["dropped"] == state["quarantined"] == 0
            print(
                f"Recovered all {len(expected)} offline readings after a forced restart. No duplicate IDs."
            )
        finally:
            stop(agent)
            stop(api)


if __name__ == "__main__":
    os.chdir(ROOT)
    build()
    with TemporaryDirectory() as temp:
        exercise(Path(temp))
