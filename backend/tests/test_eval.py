"""T10 eval harness: labels are consistent with the pipeline, metrics are right, offline run makes no calls."""

import json
from collections import Counter

from app.agent import SUGGESTED
from app.config import load_config
from app.eval import (
    LABELS,
    NOISY,
    QUESTIONS,
    RULES,
    Oracle,
    alert_scores,
    evaluate,
    perception,
    run_noisy,
)
from app.llm import CACHE, LLM

CFG = load_config(RULES)
L = json.loads(LABELS.read_text())


def test_labels_cover_every_noisy_frame_and_fit_the_vocabulary():
    frames = json.loads(NOISY.read_text())["frames"]
    assert len(frames) >= 40 and [f["frame_id"] for f in frames] == list(L["frames"])
    dets, alerts, _ = run_noisy(CFG, LLM([("labels", Oracle(L["frames"]))], 10**6))
    assert set(perception(dets, L["frames"]).values()) == {1.0}  # labels survive finalise unchanged
    s = alert_scores(alerts, L["alerts"])
    assert (s["recall"], s["fp"]) == (1.0, 7)  # perfect perception: only the documented tracker splits remain
    assert {a[1] for a in alerts - Counter((a["rule_id"], a["frame"], a["severity"]) for a in L["alerts"])} == \
        {"n35", "n36", "n37", "n39"}


def test_perception_pairs_by_type_and_scores_misses_as_zero():
    want = {"a": [{"type": "person", "subtype": None, "color": None, "make": None, "action": "stand", "zone": "g"},
                  {"type": "person", "subtype": None, "color": None, "make": None, "action": "stand", "zone": "g"}],
            "b": []}
    got = {"a": [{"type": "person", "subtype": None, "color": None, "make": None, "action": "walk", "zone": "g"}]}
    s = perception(got, want)
    assert (s["type"], s["action"], s["zone"], s["count"]) == (0.5, 0.0, 0.5, 0.5)


def test_alert_scores():
    got = Counter({("r", "n1", "HIGH"): 1, ("r", "n2", "LOW"): 1})
    assert alert_scores(got, [{"rule_id": "r", "frame": "n1", "severity": "HIGH"},
                              {"rule_id": "q", "frame": "n3", "severity": "LOW"}]) == \
        {"precision": 0.5, "recall": 0.5, "tp": 1, "fp": 1, "fn": 1}


def test_offline_eval_makes_no_live_calls_and_has_the_scorecard_shape():
    assert [q for q, _ in QUESTIONS[:6]] == SUGGESTED and len(QUESTIONS) == 12
    r = evaluate(CFG, LLM([], 60, CACHE))
    assert r["llm"]["live_calls"] == 0 and r["frames"] == len(L["frames"])
    assert set(r["perception"]) == {"fields", "llm", "fallback"} and set(r["alerts"]) >= {"llm", "fallback", "oracle"}
    assert r["perception"]["fallback"]["count"] < 1  # two people in one frame, unknown nouns: the regex misses some
    assert r["alerts"]["fallback"]["recall"] < 1
    by_q = {i["question"]: i for i in r["qa"]["items"]}
    assert by_q["Did a helicopter land?"]["fallback_ok"] and by_q["Show all truck events"]["fallback_ok"]


def test_warehouse_alerts_question_needs_a_zone_filtered_answer():
    import re
    pattern = dict(QUESTIONS)["Were there any alerts at the warehouse back door?"]
    site_wide = ("8 alerts: Drone altitude out of band (14:00); Person loitering at main gate (22:55); "
                 "Person at warehouse back after hours (01:30); Unknown dark van at warehouse back (02:10).")
    zoned = "Yes: Person at warehouse back after hours (01:30) and Unknown dark van at warehouse back (02:10)."
    assert not re.search(pattern, site_wide, re.IGNORECASE | re.DOTALL) and re.search(pattern, zoned, re.IGNORECASE | re.DOTALL)
