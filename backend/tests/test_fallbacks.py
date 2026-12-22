from pathlib import Path

import pytest

from app.config import load_config
from app.fallbacks import normalise, perceive_fallback
from app.models import Frame, TelemetryReading
from app.nodes.fusion import FusedFrame, fuse
from app.sources import read_scenario

BACKEND = Path(__file__).resolve().parent.parent
CFG = load_config(BACKEND / "config" / "rules.yaml")


def scenario_fused():
    events, _ = read_scenario(BACKEND / "data" / "scenario.json")
    latest, out = None, {}
    for e in events:
        if isinstance(e, TelemetryReading):
            latest = e
        else:
            out[e.frame_id] = fuse(e, latest, CFG.tracking.max_telemetry_age_s)
    return out


FUSED = scenario_fused()

# frame_id -> [(type, subtype, color, make, model, action, zone, track_id)]
EXPECTED = {
    "f001": [("vehicle", "truck", "blue", "ford", "f150", "enter", "garage", None)],  # destination zone
    "f002": [("vehicle", "truck", "blue", "ford", "f150", "unknown", "garage", None)],
    "f003": [("vehicle", "truck", "blue", None, None, "unknown", "garage", None)],     # partial
    "f004": [("vehicle", "truck", None, "ford", "f150", "exit", "main_gate", None)],   # zone from drone
    "f005": [("person", None, None, None, None, "unknown", "garage", None)],           # low confidence
    "f007": [("vehicle", "truck", "blue", None, None, "park", "garage", None)],        # pickup -> truck
    "f008": [("vehicle", "truck", None, "ford", "f150", "exit", "main_gate", None)],   # F-150 -> f150
    "f009": [("person", None, None, None, None, "stand", "main_gate", "person_1")],
    "f012": [("person", None, None, None, None, "stand", "main_gate", "person_1")],    # waiting -> stand
    "f016": [],                                                                         # injection: no object
    "f018": [],
    "f021": [("vehicle", "van", "dark", None, None, "park", "warehouse_back", None)],
}


def fields(d):
    return (d.type.value, d.subtype and d.subtype.value, d.color, d.make, d.model, d.action.value, d.zone,
            d.track_id)


@pytest.mark.parametrize("frame_id", EXPECTED)
def test_scenario_lines(frame_id):
    dets = perceive_fallback(FUSED[frame_id], CFG.zones)
    assert [fields(d) for d in dets] == EXPECTED[frame_id]
    assert all(d.source == "fallback" for d in dets)


def test_confidence_is_evidence_based():
    low = perceive_fallback(FUSED["f005"], CFG.zones)[0].confidence
    assert low < CFG.perception.unverified_below
    for fid in ["f001", "f002", "f003", "f004", "f007", "f008", "f009", "f021"]:
        assert perceive_fallback(FUSED[fid], CFG.zones)[0].confidence >= CFG.perception.unverified_below
    full = perceive_fallback(FUSED["f002"], CFG.zones)[0].confidence       # colour, make, model literal
    partial = perceive_fallback(FUSED["f004"], CFG.zones)[0].confidence    # make and subtype inferred
    assert full > partial


@pytest.mark.parametrize("text", ["F-150", "F150", "f 150", "f150"])
def test_model_spellings_normalise(text):
    assert normalise(f"blue Ford {text} at garage") == "blue ford f150 at garage"


def fused(desc, track_ids=(), drone_zone="garage"):
    f = Frame(frame_id="x", ts="2026-12-22T12:00:00+05:30", description=desc, track_ids=list(track_ids))
    return FusedFrame(frame=f, drone_zone=drone_zone, altitude=40, battery=90, telemetry_stale=False)


@pytest.mark.parametrize("word,colour", [("dark", "dark"), ("black", "black"), ("white", "white"),
                                         ("silver", "silver"), ("grey", "grey"), ("gray", "grey")])
def test_colours(word, colour):
    assert perceive_fallback(fused(f"{word} car at main gate"), CFG.zones)[0].color == colour


def test_track_id_without_noun_still_detected():
    [d] = perceive_fallback(fused("walking near the back door", ["person_7"]), CFG.zones)
    assert (d.type.value, d.track_id, d.action.value, d.zone) == ("person", "person_7", "walk", "warehouse_back")
