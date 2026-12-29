# Development

The native launcher requires Python 3.11 or 3.12, Node.js 22 with npm, and a C++20 compiler. Run the commands below from the repository root. On first start, the launcher compiles the collector and builds the dashboard. It stores local state in `data/edge.sqlite` and committed readings in `data/history.sqlite`. Set `DATABASE_URL` to use PostgreSQL for committed readings.

## Linux and macOS

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python run.py
```

## Windows

Use an x64 Native Tools Command Prompt with the Visual Studio C++ build tools installed.

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements-dev.txt
python run.py
```

Open [the dashboard](http://127.0.0.1:8000). Press Ctrl+C to stop. Set `PORT` for a different native port, or `RELAY_PORT` to change the Compose host port.

## Frontend

For live reload, run these commands in a second terminal with the backend running on port 8000.

```sh
cd frontend
npm ci
npm run dev
```

The Vite server proxies the API and WebSocket. Run `npm run build` to refresh the assets served by FastAPI. The [third-party notices](../frontend/THIRD_PARTY_NOTICES.txt) cover the bundled UI dependencies.

## Tests

With the Python environment active, run these commands from the repository root. CMake 3.20+ and a system GoogleTest installation enable all the C++ tests. On Ubuntu the package is `libgtest-dev`. The detector and HTTP adapter also have standalone checks that run without GoogleTest.

```sh
cmake -S collector -B build/tests -DCMAKE_BUILD_TYPE=Release
cmake --build build/tests --config Release --parallel
ctest --test-dir build/tests -C Release --output-on-failure
python -m pytest -q
python scripts/smoke.py
```

The smoke test needs a compiled dashboard. Run the launcher once or build the frontend first. The test starts its own API on a free loopback port, stops the API, kills the collector while offline and verifies all queued IDs after restart. It uses a temporary data directory.

To run the database tests against both SQLite and PostgreSQL, set `TEST_DATABASE_URL` to a disposable PostgreSQL database with schema creation privileges. Each test creates and drops an isolated schema. [CI](../.github/workflows/checks.yml) runs these checks and starts the Compose stack.

## Virtual CAN on Linux

The optional SocketCAN path requires the Linux vcan driver, iproute2 and permission to create a virtual network interface.

```sh
sudo bash scripts/setup_vcan.sh
RELAY_CAN=vcan0 python run.py
```

The setup script creates the virtual interface. The collector and API run as the current user. Keep the simulator on a dedicated virtual bus. Its frame layout is specific to this project.

## Troubleshooting

- If the Compose stack exits, inspect `docker compose ps` and `docker compose logs --tail 60`.
- HTTP rates appear after two successful scrapes. Check the endpoint against the [expected JSON fields](http-server.md).
- In Docker, the system metrics reflect the environment visible to the container. Run natively for measurements from the host OS.
- History has no automatic retention policy. Stop the stack between sessions. Use a different `RELAY_DATA` directory for a fresh native session.
