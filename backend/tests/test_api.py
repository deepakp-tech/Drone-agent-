import json
import os

os.environ["GROQ_API_KEY"] = ""  # before import: no live LLM, and load_dotenv never overrides a set var

from fastapi.testclient import TestClient

from app import api

client = TestClient(api.app)


def test_health_ok():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "llm_available": False}


def test_index_served():
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]


def test_frames_truck_filter_and_q():
    rows = client.get("/frames", params={"object": "truck"}).json()
    assert rows and all(r["subtype"] == "truck" for r in rows)
    assert [r["ts"] for r in rows] == sorted(r["ts"] for r in rows)
    assert all(r["type"] == "person" for r in client.get("/frames", params={"object": "person"}).json())
    hits = client.get("/frames", params={"q": "van"}).json()
    assert hits and all("description" not in r for r in hits)


def test_alerts_and_entity():
    high = client.get("/alerts", params={"severity": "HIGH", "mode": "fallback"}).json()
    assert any(a["rule_id"] == "person_loitering" and a["entity_id"] == "person_1" for a in high)
    assert client.get("/entities/person_1").json()["entity"]["entity_id"] == "person_1"
    assert client.get("/entities/nobody").status_code == 404


def test_ask_answers_with_citations():
    a = client.post("/ask", json={"question": "Show all truck events", "mode": "fallback"}).json()
    assert a["source"] == "fallback" and a["cited_frame_ids"]
    assert client.post("/ask", json={"question": "Did a helicopter land?"}).json()["text"] == \
        "I can't answer that from the data."


def test_summary_diff_suggested_eval():
    assert client.get("/summary", params={"mode": "fallback"}).json()["source"] == "fallback"
    d = client.get("/diff").json()
    assert d["identical"] is True and d["llm"] and len(d["llm"]) == len(d["fallback"])
    assert len(client.get("/suggested").json()) == 6
    assert client.get("/eval").status_code == 200  # {} until make eval has run


def test_stream_yields_0001_alert_update(monkeypatch):
    monkeypatch.setattr(api, "MAX_SLEEP_S", 0)
    with client.stream("GET", "/stream", params={"mode": "fallback", "speed": 60}) as r:
        assert r.headers["x-accel-buffering"] == "no"
        body = "".join(r.iter_text())
    events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
    assert any(e["kind"] == "alert_update" and e["line"] == "[rule] [HIGH] Person loitering at main gate, 00:01. (alert_update)"
               for e in events)
    assert "event: done" in body and "id: 0" in body


def test_telemetry_all_readings_positions_thresholds():
    for mode in ("llm", "fallback"):
        t = client.get("/telemetry", params={"mode": mode}).json()
        n = api.STATE["sim"][mode]["db"].execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
        assert len(t["readings"]) == n > len([e for e in client.get("/events").json() if e["kind"] == "telemetry"])
        assert [r["ts"] for r in t["readings"]] == sorted(r["ts"] for r in t["readings"])
        assert set(t["readings"][0]) == {"ts", "zone", "state", "battery", "altitude"}
    assert t["zones"]["warehouse_back"] == {"pos": [150, 110], "restricted": True}
    assert set(t["zones"]) == {k for k, z in api.CFG.zones.items() if z.pos} and t["dock"] == [0, 0]  # map zones
    assert t["thresholds"] == {"altitude_min_m": 10, "altitude_max_m": 120, "battery_below": 20, "gap_s": 300}


def test_telemetry_thresholds_follow_config(monkeypatch):
    monkeypatch.setattr(api.CFG.rules.low_battery, "below", 25)
    monkeypatch.setattr(api.CFG.rules.telemetry_gap, "gap_s", 600)
    th = client.get("/telemetry").json()["thresholds"]
    assert (th["battery_below"], th["gap_s"]) == (25, 600)


def test_inject_persists_nothing():
    db = api.STATE["sim"]["llm"]["db"]
    counts = [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("frames", "alerts")]
    r = client.post("/inject", json={"description": "Unknown red van parked at warehouse back door"})
    assert r.status_code == 200
    out = r.json()
    assert out["detections"][0]["subtype"] == "van"
    assert any(line.startswith("[rule] [HIGH]") for line in out["lines"])
    assert [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("frames", "alerts")] == counts


def test_inject_fresh_sandbox_deterministic():
    body = {"description": "man climbing the fence at the warehouse back door"}
    out = client.post("/inject", json=body).json()
    assert [(a["rule_id"], a["severity"]) for a in out["alerts"]] == [("after_hours_presence", "HIGH")]
    assert len({a["id"] for a in out["alerts"]}) == len(out["alerts"])
    e = out["entities"][0]
    assert e["type"] == "person" and e["visits"] == 1 and e["zone"] == "warehouse_back"
    assert e["entity_id"] not in {"person_1"}
    assert client.post("/inject", json=body).json() == out


def test_inject_time_sets_night_rules():
    api.HITS.clear()
    body = {"description": "Man climbing fence at back door"}
    night = client.post("/inject", json={**body, "time": "02:30"}).json()
    day = client.post("/inject", json={**body, "time": "14:00"}).json()
    assert [a["rule_id"] for a in night["alerts"]] == ["after_hours_presence"]
    assert night["alerts"][0]["first_ts"].startswith("2026-12-22T21:00")  # 02:30 local belongs to the 22nd's ops day
    assert day["alerts"] == [] and day["detections"][0]["zone"] == "warehouse_back"
    assert client.post("/inject", json={**body, "time": "25:00"}).status_code == 422
    api.HITS.clear()


def test_inject_and_ask_reject_bad_input():
    assert client.post("/inject", json={"description": "   "}).status_code == 422
    assert client.post("/inject", json={"description": "x" * 501}).status_code == 422
    assert client.post("/ask", json={"question": "x" * 501}).status_code == 422


def test_rate_limit_429():
    api.HITS.clear()
    codes = [client.post("/ask", json={"question": "What objects were in the video?"}).status_code
             for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429
    api.HITS.clear()


def test_no_live_llm_calls():
    client.post("/inject", json={"description": "person standing at garage"})
    assert api.LIVE.calls == 0


def test_events_timeline_ordered_with_throttled_telemetry():
    rows = client.get("/events", params={"mode": "fallback"}).json()
    assert [r["ts"] for r in rows] == sorted(r["ts"] for r in rows)
    tel = [r for r in rows if r["kind"] == "telemetry"]
    assert 0 < len(tel) < 150
    assert {"zone", "state", "battery"} <= tel[0]["payload"].keys()
    assert any(r["kind"] == "alert_update" and "Person loitering at main gate, 00:01." in r["line"]
               for r in rows)
    log = next(r for r in rows if r["kind"] == "log")["payload"]
    assert log["entity_id"] and log["signature"].startswith("vehicle:truck") and log["zone"] == "garage"


def test_concurrent_reads_share_one_db_safely():
    """FastAPI runs sync handlers on a thread pool over one in-memory connection; parallel reads must not corrupt
    each other (seen as 500s on /diff in the browser). Handlers are called directly: TestClient serialises them."""
    from concurrent.futures import ThreadPoolExecutor
    calls = [api.diff, lambda: api.alerts("llm"), lambda: api.alerts("fallback"),
             lambda: api.frames("llm")] * 150
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(lambda f: f(), calls))  # raises if any read failed


def test_events_carry_alert_context_and_frame_detail():
    evs = client.get("/events").json()
    alerts = [e for e in evs if e["kind"] in ("alert", "alert_update", "enriched")]
    assert alerts and all(e["context"]["rule_detail"] for e in alerts)
    assert all("context" not in e for e in evs if e["kind"] in ("log", "telemetry", "resolved"))
    fid = alerts[-1]["payload"]["frame_ids"][0]
    f = client.get(f"/frames/{fid}").json()
    assert f["frame_id"] == fid and f["description"] and f["detections"]
    assert client.get("/frames/nope").status_code == 404


def test_clip_feed_same_pipeline():
    """feed=clip: the captioned real clip, indexed by the same pipeline at warehouse_back at night."""
    p = {"feed": "clip", "mode": "fallback"}
    rows = client.get("/frames", params=p).json()
    assert rows and all(r["frame_id"].startswith("c") for r in rows)
    assert {r["zone"] for r in rows} == {"warehouse_back", "street"}  # box centre inside the outline, or not
    assert client.get(f"/frames/{rows[0]['frame_id']}", params=p).json()["description"]
    tracks = {o["track_id"] for f in json.loads(api.SCENARIOS["clip"].read_text())["frames"] for o in f["objects"]}
    for m in ("fallback", "llm"):  # vision boxes + IoU tracker ids: one alert per rule per tracked object
        keys = [(a["rule_id"], a["entity_id"]) for a in client.get("/alerts", params={**p, "mode": m}).json()]
        assert len(keys) == len(set(keys)) and {e for _, e in keys} <= tracks
        assert ("after_hours_presence", "truck_1") in keys and ("unknown_vehicle_restricted", "truck_1") in keys
    assert any(e["kind"] == "alert" for e in client.get("/events", params=p).json())
    assert client.get("/summary", params=p).json()["text"]
    assert client.post("/ask", json={"question": "What objects were in the video?", **p}).json()["text"]
    d = client.get("/diff", params={"feed": "clip"}).json()  # boxes, not text: the LLM cannot change clip alerts
    assert d["identical"] and {a["zone"] for a in d["fallback"]} == {"warehouse_back"}


def test_sim_feed_is_default():
    assert client.get("/alerts").json() == client.get("/alerts", params={"feed": "sim"}).json()
    clip = {a["id"] for a in client.get("/alerts", params={"feed": "clip"}).json()}
    assert clip.isdisjoint({a["frame_ids"][0] for a in client.get("/alerts").json() if a["frame_ids"]})


def test_clip_assets_served():
    r = client.get("/clip/clip.mp4", headers={"range": "bytes=0-99"})
    assert r.status_code in (200, 206) and r.headers["content-type"] == "video/mp4"
    assert client.get("/clip/frames/001.jpg").headers["content-type"] == "image/jpeg"
    assert client.get("/clip/captions.json").json()["frames"]
