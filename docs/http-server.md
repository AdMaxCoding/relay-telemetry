# Connect a C++ HTTP server

By default, Relay measures real HTTP requests to its own FastAPI service. To monitor another server, expose a small JSON response on that server and tell the agent where to find it. The header in [examples/http_metrics.hpp](../examples/http_metrics.hpp) can be used with a threaded HTTP server.

## Instrument the request path

Keep one `relay::HttpMetrics` object for the life of the server. Take a monotonic timestamp either at enqueue time to include worker wait, or when processing starts to measure handler time. Choose one convention consistently. The following snippet shows where to record each value.

```cpp
#include "http_metrics.hpp"
relay::HttpMetrics metrics;

// When a complete request enters the worker queue
auto started = relay::HttpMetrics::Clock::now();

// At completion, including error responses. Exclude GET /metrics.
metrics.completed(started, status_code);

// In the GET /metrics handler, return this string as application/json.
auto body = metrics.json(thread_safe_queue_size);
```

Supply the HTTP response status and a thread-safe snapshot of the pending worker queue. Send the correct Content-Length and restrict this endpoint to a trusted local network. Release the worker queue lock before serializing. The example adapter test exercises concurrent updates from four threads.

A valid response could look like this.

```json
{"requests":1200,"errors":3,"queue_depth":2,"latency_ms":3.6}
```

Requests and server errors are cumulative counters. The agent computes rates from the difference between successive samples divided by monotonic elapsed time. A counter reset starts a new interval. Queue depth and latency are gauges. The header uses an exponentially weighted response time with a 20% weight for the latest completion. In Relay's own API, queue depth counts requests currently being handled.

## Select the endpoint

For a native server and native agent on one machine, start the server on port 8080. Verify its JSON at http://127.0.0.1:8080/metrics. In PowerShell, start the agent with the endpoint set.

```powershell
$env:RELAY_METRICS_URL="http://127.0.0.1:8080/metrics"
.venv\Scripts\python run.py
```

On Linux or macOS, activate the virtual environment and run this command.

```sh
RELAY_METRICS_URL=http://127.0.0.1:8080/metrics python run.py
```

With Docker Desktop, use an endpoint reachable from the container such as `http://host.docker.internal:8080/metrics` in `RELAY_METRICS_URL` before running `docker compose up --build`. If the server is intentionally restricted to localhost, run both natively. A container's localhost is its own network namespace.

Switch the dashboard source to **HTTP server**. After two valid samples, send some ordinary requests to your server and watch the rate change. The included traffic script exercises Relay's own history route only. It does not send traffic to the configured metrics address.
