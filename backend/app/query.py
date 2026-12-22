"""Typed read-only query tools (FR-17, ARCH §6.9). Structured fields only: no tool returns frame text.

`as_of` cuts rows by event time. Entity and alert rows hold end-of-run state (e.g. final severity).
"""

import json
import sqlite3
from datetime import datetime

from app.db import iso

EVENT_COLS = ("d.frame_id, d.ts, d.zone, d.obj_type AS type, d.subtype, d.color, d.make, d.model, d.action, "
              "d.entity_id")
ALERT_COLS = ("id, rule_id, severity, entity_id, zone, visit_no, message, suggested_action, explanation, frame_ids, "
              "first_ts, last_ts, occurrences, unverified, source, status, enrichment_source, enrichment_model, "
              "action_guarded")


def _cut(as_of: datetime | None) -> str:
    return iso(as_of) or "9999"


def _rows(conn: sqlite3.Connection, sql: str, args: list | tuple) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, args)]


def list_objects(conn: sqlite3.Connection, as_of: datetime | None = None) -> dict[str, list[str]]:
    """Distinct detection values seen, per field."""
    out = {}
    for key, col in (("type", "obj_type"), ("subtype", "subtype"), ("color", "color"), ("make", "make"),
                     ("zone", "zone")):
        sql = f"SELECT DISTINCT {col} FROM detections WHERE {col} IS NOT NULL AND ts <= ? ORDER BY 1"
        out[key] = [r[0] for r in conn.execute(sql, (_cut(as_of),))]
    return out


def get_events(conn: sqlite3.Connection, *, type: str | None = None, subtype: str | None = None,
               color: str | None = None, make: str | None = None, zone: str | None = None,
               start: datetime | None = None, end: datetime | None = None, text: str | None = None,
               limit: int = 100, as_of: datetime | None = None) -> list[dict]:
    """Detections in time order. `text` uses FTS5 to select frames; the matched text is never returned."""
    phrase = text and '"' + text.replace('"', '""') + '"'  # one FTS phrase: user input cannot be FTS syntax
    filters = [(f"d.{col} = ?", v) for col, v in (("obj_type", type), ("subtype", subtype), ("color", color),
                                                   ("make", make), ("zone", zone))]
    filters += [("d.ts <= ?", _cut(as_of)), ("d.ts >= ?", iso(start)), ("d.ts <= ?", iso(end)),
                ("d.frame_id IN (SELECT frame_id FROM frames_fts WHERE frames_fts MATCH ?)", phrase)]
    used = [(cond, v) for cond, v in filters if v]
    sql = (f"SELECT {EVENT_COLS} FROM detections d WHERE {' AND '.join(c for c, _ in used)} "
           "ORDER BY d.ts, d.id LIMIT ?")
    return _rows(conn, sql, [*(v for _, v in used), limit])


def _visits(conn: sqlite3.Connection, entity_id: str, as_of: datetime | None) -> list[dict]:
    sql = ("SELECT v.visit_no, v.start_ts, v.end_ts, v.left_by, v.zones, (SELECT d.frame_id FROM detections d "
           "WHERE d.entity_id = v.entity_id AND d.ts = v.start_ts ORDER BY d.id LIMIT 1) AS frame_id "
           "FROM visits v WHERE v.entity_id = ? AND v.start_ts <= ? ORDER BY v.visit_no")
    rows = _rows(conn, sql, (entity_id, _cut(as_of)))
    for r in rows:
        r["zones"] = json.loads(r["zones"])
    return rows


def get_entity_history(conn: sqlite3.Connection, entity_id: str, as_of: datetime | None = None) -> dict:
    sql = "SELECT entity_id, type, signature, first_seen, last_seen, visits FROM entities WHERE entity_id = ?"
    entity = _rows(conn, sql, (entity_id,))
    return {"entity": entity[0] if entity else None, "visits": _visits(conn, entity_id, as_of)}


def count_visits(conn: sqlite3.Connection, entity_id: str, as_of: datetime | None = None) -> dict:
    """Visit count with each visit's start time and first frame (for citations)."""
    visits = _visits(conn, entity_id, as_of)
    sig = conn.execute("SELECT signature FROM entities WHERE entity_id = ?", (entity_id,)).fetchone()
    return {"entity_id": entity_id, "signature": sig and sig[0], "visits": len(visits),
            "start_ts": [v["start_ts"] for v in visits], "frame_ids": [v["frame_id"] for v in visits]}


def get_alerts(conn: sqlite3.Connection, severity: str | None = None, rule_id: str | None = None,
               as_of: datetime | None = None) -> list[dict]:
    sql = (f"SELECT {ALERT_COLS} FROM alerts WHERE first_ts <= ? AND (? IS NULL OR severity = ?) "
           "AND (? IS NULL OR rule_id = ?) ORDER BY first_ts, id")
    rows = _rows(conn, sql, (_cut(as_of), severity, severity, rule_id, rule_id))
    for r in rows:
        r["frame_ids"] = json.loads(r["frame_ids"])
    return rows


def summary_stats(conn: sqlite3.Connection, as_of: datetime | None = None) -> dict:
    cut = _cut(as_of)

    def one(sql: str) -> int:
        return conn.execute(sql, (cut,)).fetchone()[0]

    people, vehicles = (one(f"SELECT COUNT(DISTINCT entity_id) FROM detections WHERE obj_type = '{t}' AND ts <= ?")
                        for t in ("person", "vehicle"))
    zone = conn.execute("SELECT zone FROM detections WHERE ts <= ? AND zone IS NOT NULL GROUP BY zone "
                        "ORDER BY COUNT(*) DESC, zone LIMIT 1", (cut,)).fetchone()
    return {"frames": one("SELECT COUNT(*) FROM frames WHERE ts <= ?"), "people": people, "vehicles": vehicles,
            "alerts": one("SELECT COUNT(*) FROM alerts WHERE first_ts <= ?"), "busiest_zone": zone and zone[0]}
