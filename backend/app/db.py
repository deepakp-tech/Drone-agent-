"""SQLite index (FR-16, ARCH §8). Timestamps are UTC ISO text. One scenario run per DB."""

import json
import sqlite3
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path

from pydantic import BaseModel

from app.models import Alert, Detection, EntityState, TelemetryReading
from app.nodes.fusion import FusedFrame
from app.nodes.tracker import Tracker
from app.sources import Rejected

SCHEMA = """
CREATE TABLE telemetry (ts TEXT, zone TEXT, altitude REAL, battery REAL, state TEXT, lat REAL, lon REAL);
CREATE TABLE frames (frame_id TEXT PRIMARY KEY, ts TEXT, description TEXT, zone TEXT,
                     altitude REAL, telemetry_stale INTEGER);
CREATE TABLE detections (id INTEGER PRIMARY KEY, frame_id TEXT, ts TEXT, obj_type TEXT,
                         subtype TEXT, color TEXT, make TEXT, model TEXT, action TEXT, zone TEXT,
                         confidence REAL, track_id TEXT, entity_id TEXT, source TEXT, llm_model TEXT);
CREATE TABLE entities (entity_id TEXT PRIMARY KEY, type TEXT, signature TEXT, visits INTEGER,
                       visit_open INTEGER, visit_started TEXT, first_seen TEXT, last_seen TEXT,
                       last_confirmed_ts TEXT, zone TEXT, zone_since TEXT, dwell_s REAL);
CREATE TABLE visits (entity_id TEXT, visit_no INTEGER, start_ts TEXT, end_ts TEXT, left_by TEXT, zones TEXT,
                     PRIMARY KEY (entity_id, visit_no));
CREATE TABLE alerts (id TEXT PRIMARY KEY, rule_id TEXT, severity TEXT, entity_id TEXT,
                     zone TEXT, visit_no INTEGER, message TEXT, suggested_action TEXT, explanation TEXT,
                     frame_ids TEXT, first_ts TEXT, last_ts TEXT, last_notified_ts TEXT,
                     occurrences INTEGER, unverified INTEGER, source TEXT, status TEXT,
                     enrichment_source TEXT, enrichment_model TEXT,
                     action_guarded INTEGER);
CREATE TABLE rejected (id INTEGER PRIMARY KEY, kind TEXT, raw TEXT, reason TEXT);
CREATE VIRTUAL TABLE frames_fts USING fts5(frame_id UNINDEXED, description);
CREATE INDEX idx_frames_ts ON frames(ts);
CREATE INDEX idx_telemetry_ts ON telemetry(ts);
CREATE INDEX idx_det_type_ts ON detections(obj_type, ts);
CREATE INDEX idx_det_zone_ts ON detections(zone, ts);
CREATE INDEX idx_det_entity_ts ON detections(entity_id, ts);
"""


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).isoformat() if d else None


def _row(m: BaseModel) -> dict:
    """Model -> SQLite params: enums to values, datetimes to UTC ISO, lists to JSON."""
    out = {}
    for k, v in m.model_dump().items():
        out[k] = iso(v) if isinstance(v, datetime) else v.value if isinstance(v, Enum) else \
            json.dumps(v) if isinstance(v, list) else v
    return out


def _insert(conn: sqlite3.Connection, table: str, rows: list[dict], verb: str = "INSERT") -> None:
    if rows:
        cols = list(rows[0])
        sql = f"{verb} INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})"
        conn.executemany(sql, rows)


def write_telemetry(conn: sqlite3.Connection, t: TelemetryReading) -> None:
    _insert(conn, "telemetry", [_row(t)])


def write_rejected(conn: sqlite3.Connection, rejected: list[Rejected]) -> None:
    _insert(conn, "rejected", [_row(r) for r in rejected])


def write_frame(conn: sqlite3.Connection, fused: FusedFrame, detections: list[Detection],
                entities: list[EntityState]) -> None:
    f = fused.frame
    conn.execute("INSERT INTO frames VALUES (?, ?, ?, ?, ?, ?)",
                 (f.frame_id, iso(f.ts), f.description, fused.drone_zone, fused.altitude, fused.telemetry_stale))
    conn.execute("INSERT INTO frames_fts VALUES (?, ?)", (f.frame_id, f.description))
    rows = []
    for d, e in zip(detections, entities, strict=True):
        r = _row(d)
        r["obj_type"] = r.pop("type")
        rows.append({**r, "frame_id": f.frame_id, "ts": iso(f.ts), "entity_id": e.entity_id})
    _insert(conn, "detections", rows)


def write_state(conn: sqlite3.Connection, tracker: Tracker, alerts: list[Alert]) -> None:
    """Upsert every entity, visit and alert: covers absence-closed visits and silently collapsed repeats."""
    _insert(conn, "entities", [_row(e) for e in tracker.entities.values()], "INSERT OR REPLACE")
    _insert(conn, "visits", [_row(v) for v in tracker.visits.values()], "INSERT OR REPLACE")
    _insert(conn, "alerts", [_row(a) for a in alerts], "INSERT OR REPLACE")
