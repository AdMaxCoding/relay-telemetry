"""Produce a small, bounded workload on Relay's own local API."""

import argparse
import os
import statistics
import time

import httpx

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--port", type=int, default=int(os.getenv("PORT", os.getenv("RELAY_PORT", "8000")))
    )
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}"
    with httpx.Client(base_url=url, timeout=3, trust_env=False) as client:
        if client.get("/v1/health").raise_for_status().json() != {"ok": True}:
            raise SystemExit("Start Relay on the selected port.")
        for phase, count, interval in [("Quiet", 5, 1.0), ("Busy", 120, 0.08)]:
            start = time.perf_counter()
            times = []
            for _ in range(count):
                t = time.perf_counter()
                client.get(
                    "/v1/history?source=vehicle-01&metric=speed_kmh&limit=100"
                ).raise_for_status()
                elapsed = time.perf_counter() - t
                times.append(elapsed * 1000)
                time.sleep(max(0, interval - elapsed))
            print(
                f"{phase} | {count} requests | {count / (time.perf_counter() - start):.1f} req/s"
                f" | median round trip {statistics.median(times):.2f} ms",
                flush=True,
            )
