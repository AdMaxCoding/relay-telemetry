"""Local monitoring API. Run a single worker for the in-memory live stream."""

import asyncio
import csv
import time
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from io import StringIO
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    model_validator,
)

from backend.report import report
from backend.store import Conflict, Store
from common import ROOT, UNITS
from edge.bus import replay, sample_trace
from edge.local import Local

Key = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")]


def iso(t):
    return t.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    def row(self):
        return {k: iso(v) if isinstance(v, datetime) else v for k, v in self.model_dump().items()}


class Reading(Strict):
    source_id: Key
    run_id: Key
    seq: int = Field(ge=0, le=2**63 - 1)
    observed_at: AwareDatetime
    metric: Key
    value: FiniteFloat
    unit: str

    @model_validator(mode="after")
    def valid_unit(self):
        if UNITS.get(self.metric) != self.unit:
            raise ValueError("Unknown metric or incorrect unit")
        return self


class Incident(Strict):
    id: Key
    source_id: Key
    run_id: Key
    rule: Literal["overheat", "speed_stale"]
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def chronological(self):
        if self.ended_at and self.started_at > self.ended_at:
            raise ValueError("Recovery cannot precede detection")
        return self


class Batch(Strict):
    readings: list[Reading] = Field(default_factory=list, max_length=500)
    incidents: list[Incident] = Field(default_factory=list, max_length=100)


class Control(Strict):
    profile: Literal["city", "highway", "parked"] | None = None
    loss: bool | None = None
    heat: bool | None = None
    pause: bool | None = None


class Recording(Strict):
    active: bool


class Console:
    def __init__(self):
        self.store = Store()
        self.local = Local()
        self.listeners = set()
        self.count = self.errors = self.inflight = 0
        self.ms = 0.0

    def publish(self, packet):
        for q in list(self.listeners):
            if q.full():
                # Slow readers get a fresh snapshot on reconnect.
                self.listeners.discard(q)
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(None)
            else:
                q.put_nowait(packet)

    def status(self):
        edge = self.local.status()
        now = round(time.time() * 1000)
        return dict(
            **edge, **self.store.status(), now=now, online=now - edge.get("updated", 0) < 3000
        )

    async def pulse(self):
        while True:
            await asyncio.sleep(1)
            if self.listeners:
                try:
                    self.publish(dict(status=await asyncio.to_thread(self.status)))
                except Exception:
                    self.publish(None)


@asynccontextmanager
async def lifespan(app):
    app.state.relay = Console()
    task = asyncio.create_task(app.state.relay.pulse())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Relay", version="1.0", lifespan=lifespan)


@app.middleware("http")
async def measure(request, call_next):
    state = app.state.relay
    if request.url.path in {"/metrics", "/v1/health"}:
        return await call_next(request)
    state.inflight += 1
    start = time.perf_counter()
    try:
        result = await call_next(request)
        state.errors += int(result.status_code >= 500)
        return result
    except Exception:
        state.errors += 1
        raise
    finally:
        state.inflight -= 1
        state.count += 1
        state.ms = state.ms * 0.8 + (time.perf_counter() - start) * 200


@app.get("/metrics")
async def metrics():
    s = app.state.relay
    return dict(
        requests=s.count, errors=s.errors, queue_depth=s.inflight, latency_ms=round(s.ms, 3)
    )


@app.get("/v1/health")
def health():
    return {"ok": True}


@app.get("/v1/status")
def status():
    return app.state.relay.status()


@app.get("/v1/sources")
def sources():
    return {
        "vehicle-01": list(UNITS)[:5],
        "host-01": list(UNITS)[5:9],
        "server-01": list(UNITS)[9:],
    }


@app.post("/v1/batches")
async def write(batch: Batch):
    s = app.state.relay
    data = [item.row() for item in batch.readings]
    events = [event.row() for event in batch.incidents]
    if not data and not events:
        raise HTTPException(422, "Empty batch")
    try:
        inserted = await asyncio.to_thread(s.store.write, data, events)
    except Conflict as e:
        raise HTTPException(409, str(e)) from e
    if inserted:
        s.publish(dict(delta=inserted))
    return dict(acknowledged=len(data) + len(events), inserted=len(inserted))


@app.get("/v1/incidents")
def incidents():
    return app.state.relay.store.status()["incidents"]


def csv_file(name, fields, rows):
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(fields)
    writer.writerows(rows)
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )


@app.get("/v1/history")
def history(
    source: Key | None = None,
    metric: Key | None = None,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    limit: int = Query(5000, ge=1, le=50000),
    offset: int = Query(0, ge=0),
    format: Literal["json", "csv"] = "json",
):
    end = end or datetime.now(UTC)
    start = start or end - timedelta(seconds=60)
    if end < start or end - start > timedelta(hours=24):
        raise HTTPException(422, "Choose an ordered window of up to 24 hours")
    rows = app.state.relay.store.history(iso(start), iso(end), source, metric, limit, offset)
    if format == "csv":
        fields = [
            "observed_at",
            "source_id",
            "metric",
            "value",
            "unit",
            "run_id",
            "seq",
            "received_at",
        ]
        return csv_file("relay-history", fields, ([r[k] for k in fields] for r in rows))
    return rows


@app.post("/v1/control")
async def control(body: Control):
    s = app.state.relay
    await asyncio.to_thread(s.local.control, body.model_dump(exclude_none=True))
    result = await asyncio.to_thread(s.status)
    s.publish(dict(status=result))
    return result


@app.get("/v1/recordings")
def recordings():
    return [
        dict(id="example", created=0, ticks=100, duration=10000),
        *app.state.relay.local.captures(),
    ]


@app.post("/v1/recordings")
def record(body: Recording):
    return dict(id=app.state.relay.local.recording(body.active))


@app.get("/v1/recordings/{key}")
def recording(
    key: Key,
    timeout: int = Query(1000, ge=100, le=60000),
    format: Literal["json", "csv", "html"] = "json",
):
    trace = sample_trace() if key == "example" else app.state.relay.local.trace(key)
    if not trace:
        raise HTTPException(404, "No ticks recorded yet")
    if format == "html":
        return Response(
            report(trace),
            media_type="text/html",
            headers={"Content-Disposition": 'attachment; filename="Relay-Replay.html"'},
        )
    if format == "csv":
        return csv_file(
            "relay-trace", ["elapsed_ms", "frames"], ((t, " ".join(f)) for t, f in trace)
        )
    return dict(baseline=replay(trace, 500), candidate=replay(trace, timeout))


@app.websocket("/v1/live")
async def live(ws: WebSocket):
    await ws.accept()
    s = app.state.relay
    listener = asyncio.Queue(maxsize=128)
    s.listeners.add(listener)
    try:
        end = datetime.now(UTC)
        samples = await asyncio.to_thread(
            s.store.history, iso(end - timedelta(seconds=61)), iso(end)
        )
        await ws.send_json(dict(snapshot=samples, status=await asyncio.to_thread(s.status)))
        while True:
            packet = await listener.get()
            if packet is None:
                await ws.close(code=1013)
                return
            await asyncio.wait_for(ws.send_json(packet), timeout=5)
    except (TimeoutError, WebSocketDisconnect, OSError):
        pass
    finally:
        s.listeners.discard(listener)


app.mount(
    "/",
    StaticFiles(directory=ROOT / "frontend" / "dist", html=True, check_dir=False),
    name="console",
)
