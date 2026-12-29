#!/usr/bin/env bash
# Optional Linux loopback only. Run with sudo on the machine running the collector.
set -eu
if [ "$(id -u)" -ne 0 ]; then
  echo "Run sudo bash scripts/setup_vcan.sh to create virtual interface vcan0." >&2
  exit 1
fi
if ! ip link show vcan0 >/dev/null 2>&1; then
  if command -v modprobe >/dev/null; then modprobe vcan || true; fi
  ip link add dev vcan0 type vcan
fi
if ! ip -details -json link show vcan0 | python3 -c 'import json,sys;sys.exit(json.load(sys.stdin)[0].get("linkinfo",{}).get("info_kind")!="vcan")'; then
  echo "Refusing to use an interface other than virtual CAN." >&2
  exit 1
fi
ip link set up vcan0
ip -details link show vcan0
