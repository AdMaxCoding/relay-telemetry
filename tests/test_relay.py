"""Acceptance checks for delivery, history, crash recovery and recorded faults."""

import csv
import time
from io import StringIO

import httpx
import pytest

from backend.store import Conflict
from common import stamp
from edge.agent import counters, upload_once, validate_metrics
from edge.bus import replay, sample_trace
from edge.local import Local


def reading(seq=1):
    return dict(
        source_id="vehicle-01",
        run_id="drive-1",
        seq=seq,
        metric="speed_kmh",
        unit="km/h",
        value=87.0,
        observed_at=stamp(int(time.time() * 1000) - 100),
    )


def test_batch_is_atomic(store):
    r = reading()
    assert store.write([r], []) == [r]
    assert store.write([r], []) == []
    with pytest.raises(Conflict):
        store.write([reading(2), {**r, "value": 1}], [])
    assert store.status()["total"] == 1
    assert store.write([{**r, "run_id": "drive-2"}], []) != []


def test_old_retry_does_not_reopen_incident(store):
    event = dict(
        id="lost",
        source_id="vehicle-01",
        run_id="first",
        rule="speed_stale",
        started_at=stamp(500),
        ended_at=None,
    )
    recovered = {**event, "ended_at": stamp(800)}
    for change in [event, recovered, event, recovered]:
        store.write([], [change])
    assert store.status()["incidents"] == [recovered]
    with pytest.raises(Conflict):
        store.write([], [{**event, "ended_at": stamp(900)}])


def test_lost_ack_and_restart(store, local, client):
    r = reading()
    local.enqueue([r], {})

    def lose_response(request):
        # Simulate the client timing out after the server transaction committed.
        store.write([r], [])
        raise httpx.ReadTimeout("No acknowledgement")

    with httpx.Client(transport=httpx.MockTransport(lose_response)) as unreliable:
        with pytest.raises(httpx.ReadTimeout):
            upload_once(local, unreliable)
    restarted = Local(local.path)
    assert restarted.pending()[0][1] == r
    assert upload_once(restarted, client) == 1
    assert not restarted.pending()
    assert store.status()["total"] == 1


def test_fifo_capacity_and_pause(local, monkeypatch, client):
    monkeypatch.setattr("edge.local.MAX_PENDING", 51)
    local.control({"pause": True})
    local.enqueue([reading(i) for i in range(54)], {})
    assert upload_once(local, client) == 0
    assert local.status()["dropped"] == 3
    local.control({"pause": False})
    assert upload_once(local, client) == 50
    assert local.pending()[0][1]["seq"] == 50
    assert upload_once(local, client) == 1


def test_bad_records_quarantined(local, client):
    local.enqueue([{**reading(), "unit": "mph"}], {})
    assert upload_once(local, client) == 1
    assert local.status()["quarantined"] == 1
    local.enqueue([reading()], {})
    assert upload_once(local, client) == 1
    assert client.get("/v1/status").json()["total"] == 1


def test_history_csv_and_validation(client):
    r = reading()
    for body in [
        {},
        {"readings": [{**r, "seq": -1}]},
        {"readings": [{**r, "unit": "V"}]},
        {"readings": [{**r, "observed_at": "2026-10-10T10:01:00"}]},
        {"readings": [{**r, "metric": "unknown"}]},
    ]:
        assert client.post("/v1/batches", json=body).status_code == 422
    assert client.post("/v1/batches", json={"readings": [r, reading(2)]}).json()["inserted"] == 2
    assert client.post("/v1/batches", json={"readings": [{**r, "value": 45}]}).status_code == 409
    assert client.get("/v1/history?limit=50001").status_code == 422
    assert (
        client.get("/v1/history", params={"start": stamp(0), "end": stamp(86400001)}).status_code
        == 422
    )
    assert client.get("/v1/history?source=host-01").json() == []
    assert len(client.get("/v1/history?offset=1").json()) == 1
    csv_text = client.get("/v1/history?format=csv&metric=speed_kmh").text
    rows = list(csv.DictReader(StringIO(csv_text)))
    assert [d["seq"] for d in rows] == ["1", "2"]


def test_websocket_committed_updates(client):
    with client.websocket_connect("/v1/live") as sock:
        assert sock.receive_json()["snapshot"] == []
        r = reading()
        resp = client.post("/v1/batches", json={"readings": [r]})
        assert resp.json() == {"inserted": 1, "acknowledged": 1}
        for _ in range(3):
            obj = sock.receive_json()
            if "delta" in obj:
                assert obj["delta"] == [r]
                break
        else:
            pytest.fail("No delta published")


def test_replay_isolated(client, local):
    k = client.post("/v1/recordings", json={"active": True}).json()["id"]
    for t, frames in sample_trace():
        local.capture(k, t, frames)
    client.post("/v1/recordings", json={"active": False})
    assert local.trace(k) == sample_trace()
    data = client.get("/v1/recordings/" + k + "?timeout=1000").json()
    assert [e["ms"] for e in data["baseline"]["events"]] == [2500, 7100]
    assert [e["ms"] for e in data["candidate"]["events"]] == [3000, 7100]
    assert data["candidate"] == replay(sample_trace(), 1000)
    assert replay(sample_trace(), 6000)["events"] == []
    assert client.get("/v1/incidents").json() == []
    assert client.get("/v1/status").json()["total"] == 0


def test_malformed_frames_cannot_mask_stale_signal():
    result = replay([(0, ["101#6603"]), (400, ["101#FFFF"]), (505, []), (710, ["101#0000"])], 500)
    assert result["rejected"] == 1
    assert result["speeds"] == [[0, 87.0], [710, 0.0]]
    assert [e["ms"] for e in result["events"]] == [500, 710]


def test_metrics_counter_reset():
    a = {"requests": 50, "errors": 1, "queue_depth": 2, "latency_ms": 4.8}
    b = {**a, "requests": 60}
    assert counters(b, a, 2)["requests_s"] == 5
    assert counters(a, b, 1) == {}
    assert counters(a, None, 1) == {}
    with pytest.raises(ValueError):
        validate_metrics({**a, "latency_ms": "NaN"})


def test_interrupted_input_vs_interrupted_upload(client, local):
    # The same 100 scheduled slots: speed disappears for 50 of them only in the first run.
    trace = sample_trace()
    captured = replay(trace, 500)["speeds"]
    assert len(captured) == 50
    for t, value in captured:
        local.enqueue([{**reading(t // 100), "value": value}], {})
    assert upload_once(local, client) == 50
    for seq in range(1, 101):
        if seq in (21, 71):
            local.control({"pause": seq == 21})
        local.enqueue([{**reading(seq), "run_id": "drive-2"}], {})
        if seq in (20, 70, 100):
            upload_once(local, client)
        if seq == 70:
            assert local.status()["queued"] == 50
    while local.pending():
        upload_once(local, client)
    rows = client.get("/v1/history").json()
    assert len([r for r in rows if r["run_id"] == "drive-1"]) == 50
    assert {r["seq"] for r in rows if r["run_id"] == "drive-2"} == set(range(1, 101))


def test_portable_report(client):
    response = client.get("/v1/recordings/example?format=html")
    assert response.status_code == 200
    assert 'filename="Relay-Replay.html"' in response.headers["content-disposition"]
    assert "__TRACE__" not in response.text
    assert "[2500,true]" in response.text and "[7100,false]" in response.text
    assert "https://" not in response.text
