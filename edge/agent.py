"""Simulate a drive, collect local metrics, and deliver durable batches over HTTP."""

import math
import os
import queue
import signal
import subprocess
import threading
import time
from uuid import uuid4

import httpx
import psutil

from common import API, BIN, UNITS, stamp
from edge.bus import Sender, Vehicle, parse
from edge.local import Local

IFACE = os.getenv("RELAY_CAN")
METRICS = os.getenv("RELAY_METRICS_URL", API + "/metrics")


def upload_once(local, client, size=50, base_url=API):
    if local.settings()["pause"]:
        return 0
    rows = local.pending(size)
    if not rows:
        return 0
    batch = {"readings": [], "incidents": []}
    for _, row in rows:
        batch["incidents" if "rule" in row else "readings"].append(row)
    response = client.post(base_url + "/v1/batches", json=batch)
    if response.status_code in (409, 422):
        # Preserve rejected data with its reason for inspection.
        local.finish(rows[-1][0], response.text[:1000])
    else:
        response.raise_for_status()
        if response.json().get("acknowledged") != len(rows):
            raise ValueError("Batch acknowledgement mismatch")
        local.finish(rows[-1][0])
    return len(rows)


def upload(local, stop):
    with httpx.Client(timeout=2, trust_env=False) as client:
        delay = 0.15
        while not stop.is_set():
            try:
                sent = upload_once(local, client)
                delay = 0.15
                stop.wait(0.012 if sent == 50 else 0.09)
            except (httpx.HTTPError, ValueError):
                stop.wait(delay)
                delay = min(delay * 2, 3)


def validate_metrics(payload):
    fields = ("requests", "errors", "latency_ms", "queue_depth")
    result = {key: float(payload[key]) for key in fields}
    if any(not math.isfinite(value) or value < 0 for value in result.values()):
        raise ValueError("Metrics must be finite and nonnegative")
    return result


def counters(cur, previous, elapsed):
    if previous is None or elapsed <= 0:
        return {}
    if any(cur[k] < previous[k] for k in ("requests", "errors")):
        return {}
    return {
        "requests_s": (cur["requests"] - previous["requests"]) / elapsed,
        "errors_s": (cur["errors"] - previous["errors"]) / elapsed,
        "latency_ms": cur["latency_ms"],
        "queue_depth": cur["queue_depth"],
    }


def telemetry(out, stop):
    """A slow /metrics endpoint must never stall the vehicle loop."""
    last = None
    then = time.monotonic()
    psutil.cpu_percent()
    with httpx.Client(timeout=0.55, trust_env=False) as client:
        while not stop.wait(1):
            host = {
                "cpu_pct": psutil.cpu_percent(),
                "memory_pct": psutil.virtual_memory().percent,
                "disk_pct": psutil.disk_usage(os.path.abspath(os.sep)).percent,
                "uptime_h": (time.time() - psutil.boot_time()) / 3600,
            }
            out.put(("host-01", host))
            try:
                cur = validate_metrics(client.get(METRICS).raise_for_status().json())
                now = time.monotonic()
                server = counters(cur, last, now - then)
                if server:
                    out.put(("server-01", server))
                last, then = cur, now
            except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError):
                last = None


def collect(local, stop, native):
    sender = Sender(IFACE) if IFACE else None
    extra = queue.Queue(maxsize=32)
    workers = [
        threading.Thread(target=fn, args=(arg, stop), daemon=True)
        for fn, arg in ((upload, local), (telemetry, extra))
    ]
    for worker in workers:
        worker.start()
    car, run = Vehicle(), uuid4().hex
    opened, recording = {}, None
    start, wall = time.monotonic(), time.time_ns() // 1_000_000
    target, n, seq, rejected = start, 0, 0, 0
    print(f"Collector ready ({IFACE or 'direct frames'})", flush=True)
    while not stop.is_set():
        if not all(t.is_alive() for t in workers):
            raise RuntimeError("Collector worker stopped")
        ctrl = local.settings()
        now = round((time.monotonic() - start) * 1000)
        frames = car.tick(n, ctrl)
        if sender:
            sender.send(frames)
            frames = []
        native.stdin.write(f"{now} {' '.join(frames)}\n")
        native.stdin.flush()
        line = native.stdout.readline()
        if not line:
            raise RuntimeError("Native collector exited")
        at, bad, raw, values, changes = parse(line)
        rejected += bad
        if ctrl["record"]:
            if ctrl["record"] != recording:
                recording, origin = ctrl["record"], at
            local.capture(recording, at - origin, raw)
        sources = [("vehicle-01", values)]
        while not extra.empty():
            source, gauges = extra.get_nowait()
            sources.append((source, gauges.items()))
        rows = []
        for source, metrics in sources:
            for metric, value in metrics:
                seq += 1
                rows.append(
                    dict(
                        source_id=source,
                        run_id=run,
                        seq=seq,
                        metric=metric,
                        value=round(value, 3),
                        unit=UNITS[metric],
                        observed_at=stamp(wall + at),
                    )
                )
        for rule, active, t in changes:
            if active:
                opened[rule] = dict(
                    id=uuid4().hex,
                    source_id="vehicle-01",
                    run_id=run,
                    rule=rule,
                    started_at=stamp(wall + t),
                )
            event = opened[rule] if active else opened.pop(rule)
            rows.append({**event, "ended_at": None if active else stamp(wall + t)})
        local.enqueue(
            rows,
            dict(
                run=run,
                captured=seq,
                invalid=rejected,
                bus=IFACE or "Direct",
                open_rules=list(opened),
                external=METRICS != API + "/metrics",
            ),
        )
        n += 1
        target = max(target + 0.1, time.monotonic())
        stop.wait(max(0, target - time.monotonic()))


def main():
    stop = threading.Event()
    for name in [signal.SIGINT, signal.SIGTERM]:
        signal.signal(name, lambda *_: stop.set())
    local = Local()
    local.control({"record": None, "loss": False, "pause": False, "heat": False})
    args = [str(BIN)] + (["--interface", IFACE] if IFACE else [])
    with subprocess.Popen(
        args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,
        start_new_session=os.name == "posix",
    ) as native:
        try:
            collect(local, stop, native)
        finally:
            stop.set()
            native.stdin.close()


if __name__ == "__main__":
    main()
