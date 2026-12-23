"""Question answering (FR-18, FR-19, ARCH §6.9): an LLM tool-calling loop (max 3 steps) over the typed query
tools, post-checked; fallback is an intent router + slots matched against DB values.

Both paths use the query tools only, so answers are built from structured fields and cite frame ids.
Summary (FR-20): one sentence by the LLM from structured stats, template fallback.
"""

import json
import re
import sqlite3
from datetime import datetime
from typing import Literal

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
SUGGESTED = ["What objects were in the video?", "How many times did the truck come in?", "Show all truck events",
             "Show HIGH alerts", "Summarise the day", "Did a helicopter land?"]
QA_VERSION = "qa-2"
MAX_STEPS = 3
MAX_ROWS = 40  # rows per tool result shown to the LLM; "count" is always the full count
EVENT_ARGS = ("type", "subtype", "color", "make", "zone", "text")
ALERT_KEYS = ("rule_id", "severity", "entity_id", "zone", "status", "message", "occurrences", "frame_ids")
NOUN_FIELDS = {  # "8 people" must match a field of the same kind; "count" is named after its tool
    **dict.fromkeys(["people", "persons", "person"], ("people",)), **dict.fromkeys(["vehicles", "vehicle"], ("vehicles",)),
    **dict.fromkeys(["alerts", "alert"], ("alerts", "get_alerts_count")), "frames": ("frames",),
    **dict.fromkeys(["events", "detections"], ("get_events_count",)), **dict.fromkeys(["times", "visits"], ("visits",))}
COUNTED = re.compile(rf"(?<![\w.:-])(\d+)\s+(?:\w+\s+){{0,2}}?({'|'.join(NOUN_FIELDS)})\b", re.IGNORECASE)
NUM = re.compile(r"(?<![\w.:-])\d+(?:\.\d+)?|(?<=:)\d+")  # not inside ids like f001 or person_1
QA_SYSTEM = f"""You answer a property owner's question about one day of drone security patrol, using tools.
Each turn reply with one step: call one tool, or set tool to "answer". Always give all four keys, for example
{{"tool": "get_events", "args": [{{"name": "subtype", "value": "truck"}}], "answer": null, "cited_frame_ids": []}}
{{"tool": "answer", "args": [], "answer": "...", "cited_frame_ids": ["f001"]}}
Tools (pass only the arguments you need; use only values listed in "vocabulary"):
- get_events(type, subtype, color, make, zone, text): detections in time order; text is a keyword search.
- count_visits(entity_id): visits of one entity; take entity_id from get_events rows.
- get_alerts(severity, rule_id): alerts raised by the rules.
- summary_stats(): counts for the day.
To answer: one or two plain sentences using only facts in the tool results, times as HH:MM exactly as given.
Put the frame ids from the tool results that support the answer in cited_frame_ids.
If the tool results cannot answer the question, answer exactly: {CANT}
When steps_left is 1 you must answer."""


class Sentence(BaseModel):
    text: str


class Arg(BaseModel):
    name: Literal["type", "subtype", "color", "make", "zone", "text", "entity_id", "severity", "rule_id"]
    value: str


class Step(BaseModel):
    """One agent step: a tool call with its arguments, or the final answer (tool == "answer").
    Four keys only: the provider checks strict schemas after generation, and models drop keys of wide flat ones."""
    tool: Literal["get_events", "count_visits", "get_alerts", "summary_stats", "answer"]
    args: list[Arg] = []
    answer: str | None = None
    cited_frame_ids: list[str] = []


def answer(conn: sqlite3.Connection, question: str, tz: str, llm: LLM | None = None) -> Answer:
    """Hybrid: cached agent answer -> router when confident -> agent (live) -> can't answer. No LLM: router."""
    routed, confident = route(conn, question, tz)
    if llm is None:
        return routed
    cached = LLM([], 0)
    cached.cache = llm.cache  # same answers, no provider: a step not in the cache raises LLMUnavailable
    if a := _try_agent(conn, question, tz, cached):
        return a
    if confident:
        return routed
    return _try_agent(conn, question, tz, llm) or _answer(CANT)


def ask_agent(conn: sqlite3.Connection, question: str, tz: str, llm: LLM) -> Answer:
    """The agent alone, router answer when it fails (the eval's agent column)."""
    return _try_agent(conn, question, tz, llm) or answer_fallback(conn, question, tz)


def _try_agent(conn: sqlite3.Connection, question: str, tz: str, llm: LLM) -> Answer | None:
    try:
        return _agent(conn, question, tz, llm)
    except LLMUnavailable:
        return None


def _agent(conn: sqlite3.Connection, question: str, tz: str, llm: LLM) -> Answer | None:
    """Plain loop: the LLM sees the question, the DB vocabulary and earlier tool results (structured rows only)."""
    steps: list[dict] = []
    ids: set[str] = set()
    for left in range(MAX_STEPS, 0, -1):
        data = json.dumps({"question": question, "vocabulary": list_objects(conn), "steps_left": left,
                           "steps": steps}, sort_keys=True)
        s, name = llm.structured("qa", QA_VERSION, QA_SYSTEM, data, Step, SLOW_TIMEOUT_S)
        if s.tool == "answer":
            return _checked(s, question, steps, ids, name)
        result, found = _tool(conn, s, tz)
        steps.append({"call": {"tool": s.tool, **{a.name: a.value for a in s.args}}, "result": result})
        ids |= found
    return None  # out of steps


def _checked(s: Step, question: str, steps: list[dict], ids: set[str], name: str | None) -> Answer | None:
    """Post-checks: an answer needs a tool result and must cite frames from it (summary_stats has none to cite);
    every number must come from the tool results or the question."""
    text = (s.answer or "").strip()
    if text == CANT:
        return Answer(text=CANT, cited_frame_ids=[], source="llm", llm_model=name)
    allowed = {float(n) for n in NUM.findall(json.dumps(steps) + " " + question)}
    stats = any(st["call"]["tool"] == "summary_stats" for st in steps)
    if (not steps or not text or not set(s.cited_frame_ids) <= ids or not (s.cited_frame_ids or stats)
            or any(float(n) not in allowed for n in NUM.findall(text)) or not _counts_match(text, steps)):
        return None
    return Answer(text=text, cited_frame_ids=list(dict.fromkeys(s.cited_frame_ids)), source="llm", llm_model=name)


def _counts_match(text: str, steps: list[dict]) -> bool:
    """Each "<number> <noun>" in the answer equals a top-level tool field of that kind (people, alerts, visits...)."""
    fields: dict[str, set[float]] = {}
    for st in steps:
        for k, v in st["result"].items():
            if isinstance(v, int | float):
                fields.setdefault(f"{st['call']['tool']}_count" if k == "count" else k, set()).add(float(v))
    return all(any(float(n) in fields.get(f, set()) for f in NOUN_FIELDS[noun.lower()])
               for n, noun in COUNTED.findall(text))


def _tool(conn: sqlite3.Connection, s: Step, tz: str) -> tuple[dict, set[str]]:
    """Runs one read-only query tool; times become local HH:MM. Returns (result, frame ids it shows)."""
    kw = {x.name: x.value for x in s.args}
    if s.tool == "summary_stats":
        return summary_stats(conn), set()
    if s.tool == "count_visits":
        c = count_visits(conn, kw.get("entity_id", ""))
        return {**c, "start_ts": [_time(t, tz) for t in c["start_ts"]]}, set(c["frame_ids"]) - {None}
    if s.tool == "get_alerts":
        rows = [{**{k: a[k] for k in ALERT_KEYS}, "time": _time(a["first_ts"], tz)}
                for a in get_alerts(conn, kw.get("severity", "").upper() or None, kw.get("rule_id"))]
    else:
        rows = [{**r, "ts": _time(r["ts"], tz)} for r in get_events(conn, **{k: kw.get(k) for k in EVENT_ARGS}, limit=ALL)]
    shown = rows[:MAX_ROWS]
    return {"count": len(rows), "rows": shown}, {f for r in shown for f in r.get("frame_ids", [r.get("frame_id")])}


def _answer(text: str, cited: list[str] | None = None) -> Answer:
    return Answer(text=text, cited_frame_ids=cited or [], source="rules")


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
    return route(conn, question, tz)[0]


def route(conn: sqlite3.Connection, question: str, tz: str) -> tuple[Answer, bool]:
    """Intent router. confident: a known intent that used every slot it matched (so the hybrid may skip the LLM)."""
    q = normalise(question)
    words = re.findall(r"[a-z0-9]+", q)
    slots = _slots(q, words, list_objects(conn))
    if "alert" in q:  # the alerts intent filters by severity only: a zone or object slot would be ignored
        sev = next((s for s in ("HIGH", "MEDIUM", "LOW") if s.lower() in words), None)
        rows = get_alerts(conn, severity=sev)
        text = "; ".join(f"{a['message']} ({_time(a['first_ts'], tz)})" for a in rows)
        return _answer(f"{len(rows)} {sev + ' ' if sev else ''}alerts: {text}.",
                       [a["frame_ids"][0] for a in rows if a["frame_ids"]]), not slots
    if "summar" in q:
        return _answer(_summary_template(summary_stats(conn))), True
    if "object" in q:
        return _objects(get_events(conn, limit=ALL)), True
    rows = get_events(conn, **slots, limit=ALL) if slots else []
    if not rows:
        return _answer(CANT), False
    if re.search(r"how (many|often)", q):  # visits per entity: an answer only when the slots name one entity
        counts = [count_visits(conn, eid) for eid in dict.fromkeys(r["entity_id"] for r in rows)]
        text = " ".join(f"{describe(c['signature'])} came in {c['visits']} times: "
                        f"{', '.join(_time(t, tz) for t in c['start_ts'])}." for c in counts)
        return _answer(text, [f for c in counts for f in c["frame_ids"]]), len(counts) == 1
    if EVENT_WORDS & set(words):
        label = " ".join(slots[k] for k in ("color", "make", "subtype", "type") if k in slots)
        text = ", ".join(f"{_time(r['ts'], tz)} {zone_name(r['zone'])}" for r in rows)
        return _answer(f"{len(rows)} {label + ' ' if label else ''}events: {text}.",
                       [r["frame_id"] for r in rows]), True
    return _answer(CANT), False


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
