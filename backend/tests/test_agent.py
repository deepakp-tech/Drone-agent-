import json
from datetime import UTC, datetime
from pathlib import Path

from app.agent import CANT, MAX_STEPS, Step, answer, answer_fallback, ask_agent
from app.config import load_config
from app.db import connect
from app.llm import LLM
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
        assert (a.text, a.cited_frame_ids, a.source) == (text, cited, "rules"), q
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


# --- T09 agent: scripted stub models, no network ---

class Script:
    """Fake chat model for Step: replies in order (dict, or callable(data) -> dict); records every prompt."""

    def __init__(self, *replies, error: Exception | None = None):
        self.replies, self.error, self.prompts, self.data = list(replies), error, [], []

    def with_structured_output(self, schema, **kwargs):
        return self

    def invoke(self, messages):
        self.prompts.append("\n".join(t for _, t in messages))
        self.data.append(json.loads(messages[-1][1]))
        if self.error:
            raise self.error
        r = self.replies.pop(0)
        return Step.model_validate(r(self.data[-1]) if callable(r) else r)


class RateLimited(Exception):
    status_code = 429


def llm(*models: Script) -> LLM:
    return LLM([(f"m{i + 1}", m) for i, m in enumerate(models)], budget=20,
               now=lambda: datetime(2026, 12, 22, tzinfo=UTC))


def call(tool: str, **args: str) -> dict:
    return {"tool": tool, "args": [{"name": k, "value": v} for k, v in args.items()]}


TRUCKS = call("get_events", subtype="truck")
TRUCK_IDS = ["f001", "f002", "f003", "f004", "f005", "f006", "f007"]


def test_t18_agent_answer_cites_real_frames():
    m = Script(TRUCKS, {"tool": "answer", "answer": "7 truck events, first at 11:55 garage, last 18:30 main gate.",
                        "cited_frame_ids": TRUCK_IDS})
    a = ask_agent(CONN, "Show all truck events", TZ, llm(m))
    assert (a.source, a.llm_model, a.cited_frame_ids) == ("llm", "m1", TRUCK_IDS)
    assert set(a.cited_frame_ids) <= FRAMES
    tool_result = m.data[1]["steps"][0]["result"]
    assert tool_result["count"] == 7 and tool_result["rows"][0]["ts"] == "11:55"  # local time, structured rows


def test_t19_unknown_citation_or_invented_number_falls_back():
    fallback = answer_fallback(CONN, "Show all truck events", TZ)
    for bad in [{"answer": "7 truck events.", "cited_frame_ids": ["f001", "f999"]},  # id not in tool results
                {"answer": "9 truck events.", "cited_frame_ids": ["f001"]},  # 9 is in no tool result
                {"answer": "Trucks came at 13:05.", "cited_frame_ids": ["f001"]},
                {"answer": "Several truck events.", "cited_frame_ids": []}]:  # rows shown but nothing cited
        a = ask_agent(CONN, "Show all truck events", TZ, llm(Script(TRUCKS, {"tool": "answer", **bad})))
        assert a == fallback, bad


def test_helicopter_cant_answer():
    m = Script(call("get_events", text="helicopter"), {"tool": "answer", "answer": CANT})
    a = ask_agent(CONN, "Did a helicopter land?", TZ, llm(m))
    assert (a.text, a.cited_frame_ids, a.source) == (CANT, [], "llm")
    hallucinated = Script({"tool": "answer", "answer": "Yes, a helicopter landed on the garage."})  # no tool call
    assert ask_agent(CONN, "Did a helicopter land?", TZ, llm(hallucinated)).text == CANT
    assert ask_agent(CONN, "Did a helicopter land?", TZ, llm(hallucinated)).source == "rules"
    denied = Script(call("get_events", text="helicopter"), {"tool": "answer", "answer": "No, a helicopter did not land."})
    assert ask_agent(CONN, "Did a helicopter land?", TZ, llm(denied)) == answer_fallback(CONN, "Did a helicopter land?", TZ)
    stats = Script(call("summary_stats"), {"tool": "answer", "answer": "22 frames and 8 alerts."})  # nothing to cite
    assert ask_agent(CONN, "Summarise the day", TZ, llm(stats)).source == "llm"


def test_429_moves_to_next_model():
    m1 = Script(error=RateLimited("Rate limit reached: requests per minute (RPM)"))
    m2 = Script(TRUCKS, {"tool": "answer", "answer": "7 truck events.", "cited_frame_ids": TRUCK_IDS})
    a = ask_agent(CONN, "Show all truck events", TZ, llm(m1, m2))
    assert (a.source, a.llm_model, len(m1.prompts), len(m2.prompts)) == ("llm", "m2", 1, 2)


def test_max_three_steps_then_fallback_and_cache():
    m = Script(*[TRUCKS] * 5)
    model = llm(m)
    assert ask_agent(CONN, "Show all truck events", TZ, model).source == "rules"
    assert len(m.prompts) == MAX_STEPS
    m2 = Script(TRUCKS, {"tool": "answer", "answer": "7 truck events.", "cited_frame_ids": TRUCK_IDS})
    model = llm(m2)
    first = ask_agent(CONN, "Show all truck events", TZ, model)
    model.models = []  # provider gone: every step comes from the cache
    assert ask_agent(CONN, "Show all truck events", TZ, model) == first and first.source == "llm"


def test_visits_and_alert_tools_and_no_raw_text_in_prompts():
    def visits(data):  # take the entity id from the first tool result, as the model would
        return call("count_visits", entity_id=data["steps"][0]["result"]["rows"][0]["entity_id"])
    m = Script(TRUCKS, visits, {"tool": "answer", "answer": "The blue Ford F150 came in 2 times: 11:55 and 17:30.",
                                "cited_frame_ids": ["f001", "f005"]})
    assert ask_agent(CONN, "How many times did the truck come in?", TZ, llm(m)).source == "llm"
    m2 = Script(call("get_alerts", severity="high"),
                {"tool": "answer", "answer": "5 HIGH alerts, starting with loitering at main gate at 22:55.",
                 "cited_frame_ids": ["f010"]})
    assert ask_agent(CONN, "Show HIGH alerts", TZ, llm(m2)).source == "llm"
    raw = [r[0] for r in CONN.execute("SELECT description FROM frames")]
    assert not any(d in p for d in raw for p in m.prompts + m2.prompts)  # T15: no frame text after Perception


def test_no_llm_is_the_fallback():
    assert answer(CONN, "Show all truck events", TZ) == answer_fallback(CONN, "Show all truck events", TZ)


# --- hybrid /ask: cached agent -> confident router -> live agent -> can't answer ---

def test_hybrid_confident_router_skips_the_llm():
    m = Script()
    for q in ["Show all truck events", "How many times did the truck come in?", "Show HIGH alerts", "Summarise the day"]:
        a = answer(CONN, q, TZ, llm(m))
        assert a == answer_fallback(CONN, q, TZ) and a.source == "rules", q
    assert m.prompts == []


def test_hybrid_cached_agent_answer_wins_over_router():
    model = llm(Script(TRUCKS, {"tool": "answer", "answer": "7 truck events.", "cited_frame_ids": TRUCK_IDS}))
    first = ask_agent(CONN, "Show all truck events", TZ, model)
    model.models = []
    assert answer(CONN, "Show all truck events", TZ, model) == first and first.source == "llm"


def test_hybrid_unsure_router_asks_the_agent_else_cant_answer():
    m = Script(call("get_events", subtype="truck"),
               {"tool": "answer", "answer": "The truck was blue.", "cited_frame_ids": ["f001"]})
    a = answer(CONN, "What color was the truck?", TZ, llm(m))
    assert (a.text, a.source) == ("The truck was blue.", "llm")
    # router would list visits per person (two entities): not confident; the agent's answer fails its checks
    bad = Script(call("summary_stats"), {"tool": "answer", "answer": "8 people were seen."})
    a = answer(CONN, "How many people were seen?", TZ, llm(bad))
    assert (a.text, a.cited_frame_ids, a.source) == (CANT, [], "rules")
    alerts_at = answer(CONN, "Any alerts at the warehouse back?", TZ, llm(Script(error=RuntimeError("down"))))
    assert alerts_at.text == CANT  # router would ignore the zone and list every alert


def test_numbers_must_match_a_field_of_the_same_noun():
    def ask(text):
        m = Script(call("summary_stats"), {"tool": "answer", "answer": text})
        return ask_agent(CONN, "Summarise the day", TZ, llm(m)).source
    assert ask("8 people were seen.") == "rules"  # 8 is the alert count, people is 2
    assert ask("2 people, 2 vehicles and 8 alerts across 22 frames.") == "llm"
    assert ask("22 alerts were raised.") == "rules"
