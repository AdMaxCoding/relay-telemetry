"""Wire format for the simulator, native collector and deterministic replay."""

import math
import socket
import struct
import subprocess

from common import BIN, RULES


def frame(can_id: int, value: float, scale: int = 10) -> str:
    payload = (round(value * scale) & 0xFFFF).to_bytes(2, "little")
    return f"{can_id:03X}#{payload.hex().upper()}"


class Vehicle:
    def __init__(self):
        self.speed = 62.0
        self.temp = 65.0
        self.charge = 84.0

    def tick(self, n, controls):
        t = n / 10
        target = {
            "city": 62 + 19 * math.sin(t * 0.51) + 9 * math.sin(t * 1.29) + 3 * math.cos(t * 2.6),
            "highway": 111 + 6 * math.sin(t * 0.4) + 3 * math.sin(t * 1.3),
            "parked": 0,
        }[controls["profile"]]
        self.speed += max(-1.8, min(1.4, (target - self.speed) * 0.27))
        if self.speed < 0.05:
            self.speed = 0.0
        rpm = self.speed * (48 + 1.3 * math.sin(t * 0.73))
        self.charge = max(0, self.charge - self.speed / 180000)
        heat = 109 if controls["heat"] else 43 + self.speed * 0.33
        self.temp += 0.07 * (heat - self.temp)
        frames = [frame(0x102, rpm, 1)]
        if not controls["loss"]:
            frames.append(frame(0x101, self.speed))
        if n % 5 == 0:
            frames += [frame(0x103, self.temp), frame(0x104, 401 - self.speed * 0.13 + math.sin(t))]
        if n % 10 == 0:
            frames.append(frame(0x105, self.charge))
        return frames


class Sender:
    """Optional Linux loopback bus. Physical CAN devices are deliberately out of scope."""

    def __init__(self, iface):
        if not iface.startswith("vcan"):
            raise ValueError("Choose a vcan interface")
        self.sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
        self.sock.bind((iface,))

    def send(self, frames):
        for f in frames:
            self.sock.send(struct.pack("=IB3x8s", int(f[:3], 16), 2, bytes.fromhex(f[4:])))


def parse(line: str):
    ms, rejected, *tokens = line.split()
    raw, readings, events = [], [], []
    for token in tokens:
        if token.startswith("@"):
            raw.append(token[1:])
            continue
        name, value = token.split("=")
        if name[0] in "+-":
            events.append((name[1:], name[0] == "+", int(value)))
        else:
            readings.append((name, float(value)))
    return int(ms), int(rejected), raw, readings, events


def sample_trace():
    v = Vehicle()
    return [
        (i * 100, v.tick(i, {"profile": "city", "loss": 20 < i <= 70, "heat": False}))
        for i in range(1, 101)
    ]


def replay(trace, timeout):
    """Use the production executable on isolated input, with no database writes."""
    source = "".join(f"{ms} {' '.join(raw)}\n" for ms, raw in trace)
    proc = subprocess.run(
        [str(BIN), "--timeout", str(timeout)],
        text=True,
        input=source,
        capture_output=True,
        check=True,
        timeout=8,
    )
    events, speeds, rejected = [], [], 0
    for line in proc.stdout.splitlines():
        ms, bad, _, readings, changes = parse(line)
        rejected += bad
        speeds.extend([ms, val] for key, val in readings if key == "speed_kmh")
        events.extend(
            dict(rule=k, title=RULES[k], opened=opened, ms=at) for k, opened, at in changes
        )
    return dict(
        timeout=timeout,
        events=events,
        speeds=speeds,
        rejected=rejected,
        duration=trace[-1][0] if trace else 0,
    )
