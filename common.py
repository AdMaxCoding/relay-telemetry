"""Shared configuration and measurement vocabulary."""

import os
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("RELAY_DATA", ROOT / "data")).resolve()
DATA.mkdir(parents=True, exist_ok=True)
BIN = ROOT / "build" / ("collector.exe" if os.name == "nt" else "collector")
API = "http://127.0.0.1:" + os.getenv("PORT", "8000")
UNITS = {
    "speed_kmh": "km/h",
    "motor_rpm": "rpm",
    "temp_c": "°C",
    "voltage_v": "V",
    "charge_pct": "%",
    "cpu_pct": "%",
    "memory_pct": "%",
    "disk_pct": "%",
    "uptime_h": "h",
    "requests_s": "req/s",
    "errors_s": "err/s",
    "latency_ms": "ms",
    "queue_depth": "jobs",
}
RULES = {"speed_stale": "Speed signal lost", "overheat": "Motor temperature high"}


def stamp(ms: int) -> str:
    return (
        datetime.fromtimestamp(ms / 1000, UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
