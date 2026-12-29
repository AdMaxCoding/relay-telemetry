# How Relay works

An example speed frame is `101#6603`. The standard identifier is 0x101 and the payload bytes are 0x66 and 0x03. The decoder reads the little-endian value 0x0366, which equals 870. Applying the factor 0.1 gives 87.0 km/h.

```mermaid
flowchart TD
  Sim["Vehicle simulator"] --> Mode{"Transport"}
  Mode --> Pipe["Direct frames"]
  Mode --> Vcan["Linux vcan"]
  Pipe --> Cpp["C++ decoder and rules"]
  Vcan --> Cpp
  Cpp --> Raw["Recorded ticks"]
  Raw --> Replay["Isolated C++ replay"]
  Cpp --> Out["SQLite outbox"]
  Host["Host metrics"] --> Out
  HTTP["HTTP counters"] --> Out
  Out --> Sender["HTTP uploader"]
  Sender --> API["FastAPI"]
  API --> DB["PostgreSQL or SQLite"]
  DB --> API
  API --> Live["WebSocket and history"]
  Live --> UI["React dashboard"]
  Replay --> UI
```

## Frame layout and time

Every accepted frame has a standard identifier and two data bytes. The simulator uses a 100 ms tick. Linux vcan is optional. Both paths converge on the same decoder.

| Identifier | Signal | Encoding | Target rate | Accepted range |
| --- | --- | --- | --- | --- |
| 0x101 | Speed | Unsigned × 0.1 km/h | 10 Hz | 0–350 km/h |
| 0x102 | Motor speed | Unsigned rpm | 10 Hz | 0–25,000 rpm |
| 0x103 | Motor temperature | Signed × 0.1 °C | 2 Hz | −60 to 200 °C |
| 0x104 | Battery voltage | Unsigned × 0.1 V | 2 Hz | 0–1,000 V |
| 0x105 | Charge | Unsigned × 0.1% | 1 Hz | 0–100% |

[edge/bus.py](../edge/bus.py) generates city, highway and parked profiles. The motion model produces test inputs, with no physical accuracy guarantee. [collector/main.cpp](../collector/main.cpp) reads timestamped lines on an input thread and hands them through a bounded 128-tick channel to the detector. The agent normally waits for one result at a time. Bulk replay can fill the channel and block its producer.

[collector/detector.hpp](../collector/detector.hpp) works in monotonic milliseconds. The Python agent anchors each run to UTC at startup. Elapsed time drives deadlines, so a change to the wall clock cannot make a detector tick run backwards.

- The speed detector arms on the first valid frame. At 500 ms without another valid reading it opens one incident. The first valid reading clears it. A zero speed is valid. Invalid frames increment a rejection count.
- Time advances on empty ticks as well. A late tick first emits the missed deadline at its scheduled timestamp, then processes any new frames. A delayed process can report the event late. This is a soft real-time simulation.
- The thermal rule requires observations at or above 90 °C spanning at least three seconds. A sampling gap above 850 ms cancels pending qualification. Once active, a reading below 85 °C closes the alert. This hysteresis prevents repeated alerts near the threshold.
- Recording saves the raw frames and relative tick times for up to ten minutes per capture. Each replay starts with an empty detector. Begin recording before triggering the fault to include the last good frame. Recording mid-incident cannot reconstruct its earlier state.

## Recovery and consistency

[edge/agent.py](../edge/agent.py) runs the simulator, a separate host/HTTP sampling worker and an independent sender. An unavailable metrics service leaves gaps in that source. The producer commits records to [edge/local.py](../edge/local.py) before the sender attempts delivery.

1. Each reading gets a source ID, random run ID and sequence number. A restart creates a new run while queued rows keep their original IDs. Controls that inject faults or pause uploads reset at startup.
2. The sender takes the oldest 50 records or fewer and posts them to `/v1/batches`. Network failures and server errors back off from 150 ms to three seconds. Unacknowledged records stay on disk.
3. [backend/app.py](../backend/app.py) validates names, units, timestamps and bounds. [backend/store.py](../backend/store.py) writes readings and incident transitions in a transaction. The database primary key is the complete reading ID. Identical retries are acknowledged. A different payload using an existing ID rolls the whole transaction back with HTTP 409.
4. Only after a successful response with the expected count does the sender remove the acknowledged prefix. A committed write whose response goes missing can be sent again. A late retry of an open incident cannot undo a recorded recovery.
5. HTTP 409 and 422 move the entire failed batch to the local rejected table with an error message. Inspect all rows in the quarantined batch before attempting manual recovery. The sender can continue processing newer records.

The outbox defaults to 200,000 records. Once full it preserves the oldest unacknowledged data and counts dropped new records. The delivery guarantee covers valid, committed, retained records while storage remains healthy and delivery eventually resumes. Frames missed before capture, a crash before local commit, a full disk or a lost volume can cause loss. Previous runs with open incidents appear as interrupted. A reboot cannot determine when the underlying fault ended.

## Dashboard and API

The API process serves the compiled React UI, while the launcher supervises the API and agent separately. An API process exit triggers a restart. A collector failure stops the launcher and leaves committed outbox entries for the next start. The API shares the local SQLite control database with the agent. Use one agent and one API worker per data directory.

| Endpoint | Purpose |
| --- | --- |
| GET `/v1/health`, `/v1/status`, `/v1/sources` | Process health, recent rate, queue statistics and available metrics |
| POST `/v1/batches` | Commit up to 500 readings and 100 incident changes |
| GET `/v1/history` | Filter by source, metric and UTC window up to 24 hours. Use limit, offset and format for pagination or CSV. |
| GET `/v1/incidents` | Up to 200 recent incidents |
| POST `/v1/control` | Set profile, loss, heat or pause |
| GET or POST `/v1/recordings` | List recordings or change the active recording state |
| GET `/v1/recordings/example?timeout=1000` | Run both detectors in isolation. CSV returns raw ticks. HTML returns the offline speed report. |
| WebSocket `/v1/live` | Recent snapshot, committed updates and a one-second status pulse |
| GET `/metrics` | JSON HTTP counters and gauges |

The initial snapshot contains up to 5,000 rows from the last 61 seconds. A bounded per-browser queue prevents a slow reader from holding up ingestion. The client reconnects, merges by reading ID and renders four times a second. The rate tile counts committed readings observed in the last five seconds divided by five. Older backfill increases the stored count. The history table shows elapsed time from observation to API receipt, which excludes response transmission and the rest of the commit. The [delivery benchmark](measurements.md) measures through the acknowledgement.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| PORT | 8000 | Native API and agent port |
| RELAY_PORT | 8000 | Compose host port |
| RELAY_BIND | 127.0.0.1 | Native bind address. Inside Compose the app uses all container interfaces with a loopback-only host port. |
| RELAY_CAN | unset | Use direct frames or specify a virtual Linux interface |
| RELAY_DATA | data | Local state. Use one directory per running instance. |
| RELAY_MAX_PENDING | 200000 | Maximum pending rows at the edge |
| RELAY_METRICS_URL | Local /metrics | HTTP service supplying request counters |
| DATABASE_URL | unset natively | PostgreSQL connection string. Install the psycopg binary extra first. |
| TEST_DATABASE_URL | unset | Optional PostgreSQL test target with permission to create schemas |

The local setup has no user authentication, TLS, retention scheduler or multi-host orchestration. Keep it on loopback and use synthetic or non-sensitive test inputs.
