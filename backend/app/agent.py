"""Question answering. Fallback: intent router + slots matched against DB values (FR-18, ARCH §6.9).

Uses the query tools only, so answers are built from structured fields and cite frame ids.
Summary (FR-20): one sentence by the LLM from structured stats, template fallback.
"""

import json
import re
import sqlite3
from datetime import datetime

from pydantic import BaseModel

from app.fallbacks import normalise
from app.llm import LLM, LLMUnavailable
from app.models import Answer, Summary
from app.query import count_visits, get_alerts, get_events, list_objects, summary_stats
from app.render import describe, hhmm, zone_name

CANT = "I can't answer that from the data."
ALL = 10_000
SYNONYMS = {
    **dict.fromkeys(["truck", "trucks", "pickup", "f150"], ("subtype", "truck")),
    **dict.fromkeys(["van", "vans"], ("subtype", "van")),
    **dict.fromkeys(["car", "cars"], ("subtype", "car")),
    **dict.fromkeys(["person", "persons", "people", "someone"], ("type", "person")),
    **dict.fromkeys(["vehicle", "vehicles"], ("type", "vehicle")),
}
EVENT_WORDS = {"show", "list", "all", "when", "where", "events"}
SUMMARY_VERSION = "summary-2"
SLOW_TIMEOUT_S = 10  # summary and Q&A are user-facing, not on the alert path
SUMMARY_SYSTEM = """Write one plain sentence summarising a day of drone security patrol for the property owner.
Use only the JSON counts and alerts given. No lists, no speculation.
If you name an alert's severity, use exactly the severity given for that rule."""
# Words the LLM uses for each rule; a severity word near one must match that rule's alerts.
RULE_WORDS = {"person_loitering": "loiter", "after_hours_presence": r"after\W?hours", "repeat_vehicle_entry": "repeat",
              "unknown_vehicle_restricted": "unknown", "low_battery": "battery", "altitude_out_of_band": "altitude",
              "telemetry_gap": "telemetry"}
NEAR = 40  # chars either side of a severity word


class Sentence(BaseModel):
    text: str


def _answer(text: str, cited: list[str] | None = None) -> Answer:
    return Answer(text=text, cited_frame_ids=cited or [], source="fallback")


def _time(ts: str, tz: str) -> str:
    return hhmm(datetime.fromisoformat(ts), tz)


def _slots(q: str, words: list[str], objs: dict[str, list[str]]) -> dict[str, str]:
    slots = {}
    for w in words:
        if w in SYNONYMS:
            slots[SYNONYMS[w][0]] = SYNONYMS[w][1]
        elif w in objs["color"]:
            slots["color"] = w
        elif w in objs["make"]:
            slots["make"] = w
    for z in objs["zone"]:
        if zone_name(z) in q:
            slots["zone"] = z
    return slots


def answer_fallback(conn: sqlite3.Connection, question: str, tz: str) -> Answer:
    q = normalise(question)
    words = re.findall(r"[a-z0-9]+", q)
    slots = _slots(q, words, list_objects(conn))
    if "alert" in q:
        sev = next((s for s in ("HIGH", "MEDIUM", "LOW") if s.lower() in words), None)
        rows = get_alerts(conn, severity=sev)
        text = "; ".join(f"{a['message']} ({_time(a['first_ts'], tz)})" for a in rows)
        return _answer(f"{len(rows)} {sev + ' ' if sev else ''}alerts: {text}.",
                       [a["frame_ids"][0] for a in rows if a["frame_ids"]])
    if "summar" in q:
        return _answer(_summary_template(summary_stats(conn)))
    if "object" in q:
        return _objects(get_events(conn, limit=ALL))
    rows = get_events(conn, **slots, limit=ALL) if slots else []
    if not rows:
        return _answer(CANT)
    if re.search(r"how (many|often)", q):
        counts = [count_visits(conn, eid) for eid in dict.fromkeys(r["entity_id"] for r in rows)]
        text = " ".join(f"{describe(c['signature'])} came in {c['visits']} times: "
                        f"{', '.join(_time(t, tz) for t in c['start_ts'])}." for c in counts)
        return _answer(text, [f for c in counts for f in c["frame_ids"]])
    if EVENT_WORDS & set(words):
        label = " ".join(slots[k] for k in ("color", "make", "subtype", "type") if k in slots)
        text = ", ".join(f"{_time(r['ts'], tz)} {zone_name(r['zone'])}" for r in rows)
        return _answer(f"{len(rows)} {label + ' ' if label else ''}events: {text}.", [r["frame_id"] for r in rows])
    return _answer(CANT)


def summarise(conn: sqlite3.Connection, llm: LLM | None = None) -> Summary:
    s = summary_stats(conn)
    if llm:
        alerts = [{k: a[k] for k in ("rule_id", "severity", "zone", "status")} for a in get_alerts(conn)]
        try:
            out, name = llm.structured("summary", SUMMARY_VERSION, SUMMARY_SYSTEM,
                                 json.dumps({"stats": s, "alerts": alerts}, sort_keys=True), Sentence, SLOW_TIMEOUT_S)
            if _severities_match(out.text, alerts):
                return Summary(text=out.text, source="llm", llm_model=name)
        except LLMUnavailable:
            pass
    return Summary(text=_summary_template(s), source="fallback")


def _severities_match(text: str, alerts: list[dict]) -> bool:
    """Each LOW/MEDIUM/HIGH ("low battery" excepted) is paired with the nearest rule word within NEAR chars;
    that rule must have an alert at that severity."""
    sev: dict[str, set[str]] = {}
    for a in alerts:
        sev.setdefault(a["rule_id"], set()).add(a["severity"])
    for m in re.finditer(r"\b(low|medium|high)\b(?!\W*battery)", text, re.IGNORECASE):
        near = [(max(m.start() - w.end(), w.start() - m.end()), rule)
                for rule, word in RULE_WORDS.items() for w in re.finditer(word, text, re.IGNORECASE)]
        dist, rule = min(near, default=(NEAR + 1, ""))
        if dist <= NEAR and m[1].upper() not in sev.get(rule, set()):
            return False
    return True


def _summary_template(s: dict) -> str:
    return (f"{s['frames']} frames, {s['people']} people, {s['vehicles']} vehicles, {s['alerts']} alerts, "
            f"busiest zone {zone_name(s['busiest_zone'])}.")


def _objects(rows: list[dict]) -> Answer:
    """Object types with entity counts and vehicle subtypes; cites each entity's first frame."""
    if not rows:
        return _answer(CANT)
    first: dict[str, dict] = {}
    for r in rows:
        first.setdefault(r["entity_id"], r)
    parts = []
    for t in sorted({r["type"] for r in rows}):
        subs = sorted({r["subtype"] for r in rows if r["type"] == t and r["subtype"]})
        n = sum(r["type"] == t for r in first.values())
        parts.append(f"{t} x{n}" + (f" ({', '.join(subs)})" if subs else ""))
    return _answer(f"Objects seen: {', '.join(parts)}.", [r["frame_id"] for r in first.values()])
