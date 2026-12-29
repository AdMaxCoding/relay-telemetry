"""Compare single-row and batched commits on a fresh, temporary SQLite database."""

import argparse
import platform
import sqlite3
import sys
import time
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.store import Store  # noqa: E402
from common import stamp  # noqa: E402


def measure(rows, size):
    with TemporaryDirectory() as temp:
        store = Store(path=Path(temp) / "bench.sqlite", url="")
        start = time.perf_counter()
        for i in range(0, len(rows), size):
            store.write(rows[i : i + size], [])
        elapsed = time.perf_counter() - start
        assert not store.write(rows[:size], [])
        assert store.status()["total"] == len(rows)
        return len(rows) / elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=1000)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.rows < 1 or args.runs < 1:
        parser.error("rows and runs must both be positive")
    rows = [
        dict(
            source_id="vehicle-01",
            run_id="bench",
            seq=i,
            metric="speed_kmh",
            unit="km/h",
            value=60 + i % 30,
            observed_at=stamp(1700000000000 + i * 100),
        )
        for i in range(args.rows)
    ]
    print(
        platform.system(),
        platform.machine(),
        "Python",
        platform.python_version(),
        "SQLite",
        sqlite3.sqlite_version,
    )
    print(
        f"{args.runs} runs of {len(rows)} readings. Timed storage calls only, including connections and commits."
    )
    rates = {size: [] for size in (1, 50)}
    for i in range(args.runs):
        for size in [1, 50] if i % 2 == 0 else [50, 1]:
            rates[size].append(measure(rows, size))
    for size, values in rates.items():
        print(
            f"Batch {size:2d} | median {median(values):,.0f} readings/s | individual rates",
            [round(v) for v in values],
        )
    print(f"Relative throughput {median(rates[50]) / median(rates[1]):.2f}x")


if __name__ == "__main__":
    main()
