"""Build a portable speed report. All detector results come from the native binary."""

import json
from pathlib import Path

from edge.bus import replay

OPTIONS = (250, 500, 750, 1000, 2000, 6000)


def report(trace):
    results = {}
    for timeout in OPTIONS:
        run = replay(trace, timeout)
        results[timeout] = [
            [e["ms"], e["opened"]] for e in run["events"] if e["rule"] == "speed_stale"
        ]
    data = {
        "events": results,
        "duration": run["duration"],
        "speeds": run["speeds"],
        "ticks": [ms for ms, _ in trace],
    }
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    return template.replace("__TRACE__", json.dumps(data, separators=(",", ":")))


if __name__ == "__main__":
    from common import ROOT
    from edge.bus import sample_trace
    from run import build

    build()
    dest = ROOT / "Relay-Replay.html"
    dest.write_text(report(sample_trace()), encoding="utf-8")
    print(dest)
