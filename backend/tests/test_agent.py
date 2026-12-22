from pathlib import Path

from app.agent import CANT, answer_fallback
from app.config import load_config
from app.db import connect
from app.pipeline import run_scenario

BACKEND = Path(__file__).resolve().parent.parent
CFG = load_config(BACKEND / "config" / "rules.yaml")
TZ = CFG.property.timezone
CONN = connect()
run_scenario(BACKEND / "data" / "scenario.json", CFG, CONN)
FRAMES = {r[0] for r in CONN.execute("SELECT frame_id FROM frames")}

DEMO = {  # T18: the four demo questions; exact text keeps the CLI/video output stable
    "What objects were in the video?":
        ("Objects seen: person x2, vehicle x2 (truck, van).", ["f001", "f008", "f021", "f022"]),
    "How many times did the truck come in?":
        ("Blue Ford F150 came in 2 times: 11:55, 17:30.", ["f001", "f005"]),
    "Show all truck events":
        (("7 truck events: 11:55 garage, 12:00 garage, 12:10 garage, 12:20 main gate, 17:30 main gate, "
          "17:40 garage, 18:30 main gate."), ["f001", "f002", "f003", "f004", "f005", "f006", "f007"]),
    "Did a helicopter land?": ("I can't answer that from the data.", []),
}


def test_t18_demo_answers_exact_and_cited():
    for q, (text, cited) in DEMO.items():
        a = answer_fallback(CONN, q, TZ)
        assert (a.text, a.cited_frame_ids, a.source) == (text, cited, "fallback"), q
        assert "\n" not in a.text and set(a.cited_frame_ids) <= FRAMES


def test_synonyms_and_slots_from_db_values():
    assert answer_fallback(CONN, "how many visits by the blue pickup?", TZ).text.startswith("Blue Ford F150 came in 2")
    assert answer_fallback(CONN, "show van events", TZ).cited_frame_ids == ["f022"]
    assert answer_fallback(CONN, "list events at the warehouse back", TZ).cited_frame_ids == ["f021", "f022"]
    assert answer_fallback(CONN, "when was someone seen?", TZ).cited_frame_ids[0] == "f008"


def test_alerts_and_summary():
    a = answer_fallback(CONN, "any high alerts?", TZ)
    assert a.text.startswith("5 HIGH alerts: Person loitering at main gate (22:55)")
    assert set(a.cited_frame_ids) <= FRAMES
    s = answer_fallback(CONN, "give me a summary", TZ)
    assert s.text == "22 frames, 2 people, 2 vehicles, 8 alerts, busiest zone main gate."


def test_unknown_questions_cant_answer():
    for q in ["Did a helicopter land?", "What is the weather?", "show events"]:
        assert answer_fallback(CONN, q, TZ).text == CANT
