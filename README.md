# Relay

Relay records telemetry from a simulated CAN bus, the local machine and an HTTP service. A C++20 collector decodes frames and detects faults. A Python agent buffers readings in SQLite and sends them to a FastAPI service. The React dashboard streams updates over a WebSocket and can replay a recording with different alert thresholds.

The simulator lets you reproduce two failures that look identical on a live chart. At 10 Hz, dropping the speed signal for five seconds loses 50 samples. Pausing uploads for the same interval leaves 50 readings on disk. Once delivery resumes, they fill the gap in the history.

![Ten-second test with 100 expected speed samples. Dropping the input leaves 50 readings. An upload pause recovers all 100.](docs/recovery.svg)

## Run locally

From the directory containing `compose.yaml`, run the following with Docker Compose.

```sh
docker compose up --build
```

Open [Relay](http://127.0.0.1:8000) or the [API docs](http://127.0.0.1:8000/docs). Press Ctrl+C to stop. Compose keeps PostgreSQL history and the local SQLite queue in named volumes.

On Windows, `Start-Relay.cmd` starts the same stack in the background and opens the browser. Use `Stop-Relay.cmd` to stop it.

The default simulator sends encoded frames directly to the collector. No CAN hardware is required. The controls are unauthenticated, so keep the service on localhost.

## Reproduce a missing signal

1. In **Overview**, select **Vehicle 01** and click **Record drive**. Wait for a few speed readings.
2. Enable **Drop speed signal** for five seconds. The speed trace stops while motor RPM keeps updating. Turn the switch off.
3. Click **Stop recording**. In **Replay**, compare the two timeouts on the same raw frames. The replay runs in isolation and leaves stored readings unchanged.
4. Return to **Overview**, enable **Pause uploads** for five seconds, then resume. Once the queue drains, open **History** and click **Now**. The upload gap should fill in.

The built-in recording has a last good speed frame at 2.00 s. A 500 ms timeout opens an alert at 2.50 s. A 1,000 ms timeout opens it at 3.00 s. Both clear when the next frame arrives at 7.10 s. [Download the offline replay](http://127.0.0.1:8000/v1/recordings/example?format=html) from a running instance.

## Monitor an HTTP service

The **HTTP server** view tracks Relay's own API by default. Run a short burst of local requests in a second terminal to see the request rate change.

```sh
docker compose exec relay python scripts/traffic.py
```

To monitor another service, set `RELAY_METRICS_URL` to its metrics endpoint. The [C++ adapter](examples/http_metrics.hpp) exposes request totals, server errors, response time and worker queue depth.

## Development

- [Local builds, tests and virtual CAN](docs/development.md)
- [Frame format, detector rules and delivery guarantees](docs/architecture.md)
- [HTTP server integration](docs/http-server.md)
- [Recovery tests and benchmarks](docs/measurements.md)
