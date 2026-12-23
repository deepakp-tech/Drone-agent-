"""HTTP API (FR-22, ARCH §9). At import the scenario is indexed twice: "llm" (cache only) and "fallback".
Wall time (time.monotonic, LIVE.now) is used only for rate limits and the daily LLM cap, never in pipeline logic."""

import asyncio
import json
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from typing import Annotated, Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from sse_starlette.sse import EventSourceResponse

from app import query
from app.agent import SUGGESTED, answer, summarise
from app.cli import BACKEND, RULES, SCENARIO
from app.config import load_config
from app.db import connect, write_rejected
from app.fallbacks import _last_zone, normalise
from app.llm import CACHE, LLM, make_llm
from app.models import Answer, FlightState, Frame, ObjType, Summary, TelemetryReading
from app.pipeline import Event, LogLine, Pipeline
from app.render import render_alert
from app.sources import read_scenario

STATIC = BACKEND / "static"
EVAL = BACKEND / "data" / "eval_results.json"
MAX_SLEEP_S = 2.0  # cap on one replay gap, so quiet stretches don't stall the stream
DAILY_LLM_CAP = 250
RATE_PER_MIN = 10
INJECT_TS = datetime.fromisoformat("2026-12-23T02:30:00+05:30")  # night, so after-hours rules apply
DIFF_KEY = ("rule_id", "entity_id", "zone", "visit_no", "severity", "status", "unverified")
Mode = Literal["llm", "fallback"]
Feed = Literal["sim", "clip"]  # simulated day, or the captioned Pexels clip (scripts/caption_clip.py)
CLIP = BACKEND / "data" / "clip"
SCENARIOS = {"sim": SCENARIO, "clip": BACKEND / "data" / "scenario_clip.json"}

load_dotenv()
CFG = load_config(RULES)
TZ = CFG.property.timezone
LIVE = make_llm(CFG.perception)  # the only object that may call the provider: /inject and /ask
LIVE.budget, DAY = DAILY_LLM_CAP, LIVE.now().date()
HITS: dict[tuple[str, str], deque[float]] = defaultdict(deque)
DB_LOCK = threading.Lock()  # handlers run on a thread pool; one shared sqlite connection must not be read in parallel


CONTEXT_KINDS = {"alert", "alert_update", "enriched"}  # resolved events keep the context of when the rule fired


def build(scenario: Path, llm: LLM | None, sparse: bool = False) -> dict:
    """Index the scenario; keep the end-of-day pipeline, every emitted event, a thread-safe reader and summary.
    sparse (clip feed): a log line only on an entity's first sighting or zone change; the index keeps every frame."""
    conn = connect()
    events, rejected = read_scenario(scenario)
    write_rejected(conn, rejected)
    p = Pipeline(CFG, conn, llm)
    out: list[tuple[datetime, Event]] = []
    timeline: list[tuple[datetime, tuple[str, Any], dict | None]] = []  # out + throttled telemetry + alert context
    prev, pending = None, None
    zone_of: dict[str | None, str | None] = {}  # entity -> zone of its last log line (sparse only)
    for n, e in enumerate(events):
        if isinstance(e, TelemetryReading):  # keep state changes, every 10th reading, the latest before a frame
            keep = e.state != prev or n % 10 == 0
            timeline += [(e.ts, ("telemetry", e), None)] if keep else []
            prev, pending = e.state, None if keep else e
        elif pending:
            timeline.append((pending.ts, ("telemetry", pending), None))
            pending = None
        emitted = p.process(e)
        evs = [(e.ts, ev) for ev in emitted + p.enrich(emitted) if not (sparse and _repeat(ev, zone_of))]
        out += evs
        timeline += [(ts, ev, p.context(ev[1]) if ev[0] in CONTEXT_KINDS else None) for ts, ev in evs]
    reader = sqlite3.connect(":memory:", check_same_thread=False)  # read-only after startup
    conn.backup(reader)
    reader.row_factory = sqlite3.Row
    return {"db": reader, "events": out, "timeline": timeline, "summary": summarise(conn, llm)}


def _repeat(ev: Event, zone_of: dict[str | None, str | None]) -> bool:
    """A log line for an entity already logged in the same zone."""
    kind, p = ev
    if kind != "log" or not isinstance(p, LogLine):
        return False
    seen = p.entity_id in zone_of and zone_of[p.entity_id] == p.zone
    zone_of[p.entity_id] = p.zone
    return seen


STATE = {f: {m: build(path, LLM([], CFG.perception.llm_call_budget, CACHE) if m == "llm" else None, f == "clip")
             for m in ("llm", "fallback")}
         for f, path in SCENARIOS.items()}  # feed -> mode -> state; cache only, no live calls

app = FastAPI(title="Drone Security Analyst Agent")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"],
                   allow_headers=["*"])


def _line(ts: datetime, kind: str, p: Any) -> str:
    """Same tags as the CLI: [llm]/[fallback] for logs and enrichment, [rule] for alerts."""
    if kind == "log":
        return f"[{p.source}] {p.text}"
    if kind == "enriched":
        return f"[{p.enrichment_source}] {p.id} {p.explanation or ''} Suggested: {p.suggested_action}"
    return f"[rule] {render_alert(p, ts, TZ)}" + ("" if kind == "alert" else f" ({kind})")


def _limit(request: Request) -> None:
    """Per-IP, per-endpoint sliding window of one minute."""
    now = time.monotonic()
    hits = HITS[(request.url.path, request.client.host if request.client else "?")]
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= RATE_PER_MIN:
        raise HTTPException(429, f"rate limit: {RATE_PER_MIN} requests per minute")
    hits.append(now)


def _live() -> LLM:
    """App-wide daily cap: the call count restarts when the UTC date changes; past the cap nodes fall back."""
    global DAY
    if LIVE.now().date() != DAY:
        DAY, LIVE.calls = LIVE.now().date(), 0
    return LIVE


@app.get("/health")
def health() -> dict:
    return {"ok": True, "llm_available": bool(LIVE.models) and _live().calls < LIVE.budget}


@app.get("/stream")
async def stream(mode: Mode = "llm", feed: Feed = "sim", speed: Annotated[int, Query(ge=1, le=60)] = 10) -> EventSourceResponse:
    async def events():  # type: ignore[no-untyped-def]
        prev = None
        for i, (ts, (kind, p)) in enumerate(STATE[feed][mode]["events"]):
            if prev:
                await asyncio.sleep(min((ts - prev).total_seconds() / speed, MAX_SLEEP_S))
            prev = ts
            data = {"kind": kind, "ts": ts.isoformat(), "line": _line(ts, kind, p), "payload": p.model_dump(mode="json")}
            yield {"id": str(i), "event": kind, "data": json.dumps(data)}
        yield {"event": "done", "data": json.dumps({"kind": "done"})}
    return EventSourceResponse(events(), ping=15, headers={"X-Accel-Buffering": "no"})  # no proxy buffering


@app.get("/events")
def all_events(mode: Mode = "llm", feed: Feed = "sim") -> list[dict]:
    """The /stream events at once (plus throttled telemetry), so the UI can pause, step and seek locally."""
    return [{"kind": k, "ts": ts.isoformat(), "line": "" if k == "telemetry" else _line(ts, k, p),
             "payload": p.model_dump(mode="json"), **({"context": c} if c else {})}
            for ts, (k, p), c in STATE[feed][mode]["timeline"]]


@app.get("/telemetry")
def telemetry(mode: Mode = "llm", feed: Feed = "sim") -> dict:
    """Every reading (unthrottled, unlike /events) plus zone positions and the safety thresholds, for the map and charts."""
    r = CFG.rules
    with DB_LOCK:
        rows = STATE[feed][mode]["db"].execute("SELECT ts, zone, state, battery, altitude FROM telemetry ORDER BY ts").fetchall()
    return {"readings": [dict(x) for x in rows], "dock": CFG.property.dock,
            "zones": {k: {"pos": z.pos, "restricted": z.restricted} for k, z in CFG.zones.items() if z.pos},
            "thresholds": {"altitude_min_m": r.altitude_out_of_band.min_m, "altitude_max_m": r.altitude_out_of_band.max_m,
                           "battery_below": r.low_battery.below, "gap_s": r.telemetry_gap.gap_s}}


@app.get("/frames")
def frames(mode: Mode = "llm", feed: Feed = "sim", object: str | None = None, color: str | None = None, zone: str | None = None,
           start: Annotated[datetime | None, Query(alias="from")] = None, to: datetime | None = None,
           q: str | None = None) -> list[dict]:
    kind = {"type": object} if object in {t.value for t in ObjType} else {"subtype": object}
    with DB_LOCK:
        return query.get_events(STATE[feed][mode]["db"], **kind, color=color, zone=zone, start=start, end=to, text=q,
                                limit=1000)


@app.get("/frames/{frame_id}")
def frame_detail(frame_id: str, mode: Mode = "llm", feed: Feed = "sim") -> dict:
    """UI evidence view only: includes the raw description, so it is not a query tool and never reaches a prompt."""
    with DB_LOCK:
        db = STATE[feed][mode]["db"]
        row = db.execute("SELECT frame_id, ts, description, zone, altitude, telemetry_stale FROM frames "
                         "WHERE frame_id = ?", (frame_id,)).fetchone()
        dets = db.execute("SELECT obj_type AS type, subtype, color, make, model, action, zone, confidence, entity_id, "
                          "source FROM detections WHERE frame_id = ? ORDER BY id", (frame_id,)).fetchall()
    if row is None:
        raise HTTPException(404, "unknown frame")
    return {**dict(row), "detections": [dict(d) for d in dets]}


@app.get("/alerts")
def alerts(mode: Mode = "llm", feed: Feed = "sim", severity: str | None = None) -> list[dict]:
    with DB_LOCK:
        return query.get_alerts(STATE[feed][mode]["db"], severity=severity)


@app.get("/entities/{entity_id}")
def entity(entity_id: str, mode: Mode = "llm", feed: Feed = "sim") -> dict:
    with DB_LOCK:
        out = query.get_entity_history(STATE[feed][mode]["db"], entity_id)
    if out["entity"] is None:
        raise HTTPException(404, "unknown entity")
    return out


@app.get("/summary")
def summary(mode: Mode = "llm", feed: Feed = "sim") -> Summary:
    return STATE[feed][mode]["summary"]


@app.get("/diff")
def diff(feed: Feed = "sim") -> dict:
    with DB_LOCK:
        side = {m: [{k: a[k] for k in DIFF_KEY} for a in query.get_alerts(s["db"])] for m, s in STATE[feed].items()}
    return {**side, "identical": side["llm"] == side["fallback"]}


@app.get("/eval")
def eval_results() -> dict:
    return json.loads(EVAL.read_text()) if EVAL.exists() else {}  # {} = not run yet (a 404 logs a browser console error)


@app.get("/suggested")
def suggested() -> list[str]:
    return SUGGESTED


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    mode: Mode = "llm"
    feed: Feed = "sim"


@app.post("/ask")
def ask(body: AskIn, request: Request) -> Answer:
    _limit(request)
    with DB_LOCK:
        return answer(STATE[body.feed][body.mode]["db"], body.question, TZ, _live() if body.mode == "llm" else None)


class InjectIn(BaseModel):
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    zone: str | None = None
    drone_state: FlightState | None = None
    time: Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")] | None = None  # local HH:MM


def _inject_ts(hhmm: str | None) -> datetime:
    """Local HH:MM on the demo ops day (05:00 on the 22nd to 05:00 on the 23rd); default 02:30."""
    if not hhmm:
        return INJECT_TS
    h, m = map(int, hhmm.split(":"))
    day = INJECT_TS.date() - timedelta(days=0 if h < 5 else 1)
    return datetime.combine(day, dtime(h, m), INJECT_TS.tzinfo)


@app.post("/inject")
def inject(body: InjectIn, request: Request) -> dict:
    _limit(request)
    if body.zone and body.zone not in CFG.zones:  # rules look zones up in config
        raise HTTPException(422, f"unknown zone: {body.zone}")
    p = Pipeline(CFG, None, _live())  # fresh sandbox: no DB, no scenario entities
    zone = body.zone or _last_zone(normalise(body.description), CFG.zones) or "main_gate"
    at = _inject_ts(body.time)
    out = p.process(TelemetryReading(ts=at, zone=zone, altitude=40, battery=80,
                                     state=body.drone_state or FlightState.patrolling))
    ts = at + timedelta(seconds=1)
    emitted = p.process(Frame(frame_id="inject", ts=ts, description=body.description))
    out += emitted + p.enrich(emitted)
    detections, entities = p.last
    return {"detections": [d.model_dump(mode="json") for d in detections],
            "entities": [e.model_dump(mode="json") for e in entities],
            "alerts": [a.model_dump(mode="json") for a in {x.id: x for k, x in out if k != "log"}.values()],
            "lines": [_line(ts, kind, x) for kind, x in out]}


app.mount("/clip", StaticFiles(directory=CLIP), name="clip")  # clip.mp4, frames/NNN.jpg, captions.json
app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")  # after the routes: built frontend
