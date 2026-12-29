"""Fixed load, five seconds offline, real localhost HTTP and first-ack timing."""

import argparse
import hashlib
import math
import os
import platform
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import stamp  # noqa: E402
from edge.agent import upload_once  # noqa: E402
from edge.local import Local  # noqa: E402
from scripts.smoke import stop, wait_for  # noqa: E402


def revision():
    if (ROOT / ".git").exists():
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
        ).strip()
    digest = hashlib.sha256()
    for p in sorted(
        [
            *ROOT.glob("edge/*.py"),
            *ROOT.glob("backend/*.py"),
            ROOT / "common.py",
            Path(__file__).resolve(),
        ]
    ):
        digest.update(p.read_bytes())
    return "source-" + digest.hexdigest()[:12]


def key(r):
    return r["source_id"], r["seq"]


class Stopwatch:
    """Record the first valid HTTP acknowledgement for each source and slot."""

    def __init__(self, client):
        self.client = client
        self.acked = {}
        self.calls = 0

    def post(self, url, json):
        response = self.client.post(url, json=json)
        response.raise_for_status()
        if response.json()["acknowledged"] != len(json["readings"]):
            raise RuntimeError("Invalid acknowledgement")
        now = time.perf_counter()
        self.calls += 1
        for row in json["readings"]:
            self.acked.setdefault(key(row), now)
        return response


def produce(local, started, n):
    captured = {}
    for seq in range(1, 101):
        time.sleep(max(0, started + seq * 0.1 - time.perf_counter()))
        if seq == 21:
            local.control({"pause": True})
        if seq == 71:
            resume = time.perf_counter()
            local.control({"pause": False})
        t = time.perf_counter()
        observed = stamp(round(time.time() * 1000))
        batch = [
            {
                "source_id": f"vehicle-{i:02d}",
                "run_id": "benchmark",
                "seq": seq,
                "metric": "speed_kmh",
                "unit": "km/h",
                "value": 62.5,
                "observed_at": observed,
            }
            for i in range(1, n + 1)
        ]
        for r in batch:
            captured[key(r)] = t
        local.enqueue(batch, {})
    return captured, resume


def trial(directory, n, size):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = {
        k: v for k, v in os.environ.items() if not k.startswith("RELAY_") and k != "DATABASE_URL"
    }
    env.update(RELAY_DATA=str(directory), PORT=str(port))
    local = Local(directory / "edge.sqlite")
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app:app",
            "--port",
            str(port),
            "--no-access-log",
            "--log-level",
            "warning",
        ],
        cwd=ROOT,
        env=env,
    )
    try:
        with (
            httpx.Client(base_url=base, timeout=5, trust_env=False) as client,
            ThreadPoolExecutor(1) as executor,
        ):
            wait_for(lambda: client.get("/v1/health").is_success)
            timer = Stopwatch(client)
            started = time.perf_counter()
            future = executor.submit(produce, local, started, n)
            while not future.done() or len(timer.acked) < 100 * n:
                if future.done():
                    future.result()
                if time.perf_counter() - started > 120:
                    raise TimeoutError("Failed to drain after 120 seconds")
                if not upload_once(local, timer, size, base):
                    time.sleep(0.005)
            captured, resume = future.result()
            elapsed = max(timer.acked.values()) - started
            rows = client.get("/v1/history?limit=50000").raise_for_status().json()
            assert len(rows) == 100 * n and {key(r) for r in rows} == set(captured)
            assert not local.pending()
            lag = sorted(1000 * (ack - captured[k]) for k, ack in timer.acked.items())
            backlog = max(ack for (_, seq), ack in timer.acked.items() if 21 <= seq <= 70) - resume
            p95 = lag[math.ceil(0.95 * len(lag)) - 1]
            print(
                f"Limit {size:2d} | {len(rows)} unique in {elapsed:.3f}s | {len(rows) / elapsed:.2f} rows/s"
                f" | p95 {p95:.1f} ms | backlog {backlog * 1000:.1f} ms | {timer.calls} requests",
                flush=True,
            )
    finally:
        stop(server)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=int, default=4, choices=range(1, 33), metavar="1..32")
    args = parser.parse_args()
    print(
        platform.system(),
        platform.machine(),
        "logical CPUs",
        os.cpu_count(),
        "Python",
        platform.python_version(),
        revision(),
        flush=True,
    )
    print(
        f"SQLite over HTTP | {args.sources} sources at 10 Hz for 10 s | slots 21–70 held offline",
        flush=True,
    )
    for size in (1, 50):
        with TemporaryDirectory() as directory:
            trial(Path(directory), args.sources, size)
