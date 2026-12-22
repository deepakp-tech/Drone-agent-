from datetime import datetime

from app.models import Alert, Detection
from app.render import describe, render_alert, render_log

TZ = "Asia/Kolkata"
TS = datetime.fromisoformat("2026-12-22T06:30:00+00:00")  # 12:00 IST


def test_describe():
    assert describe("vehicle:truck:blue:ford:f150") == "Blue Ford F150"
    assert describe("vehicle:van:dark:_:_") == "Dark van"
    assert describe("person:_:_:_:_") == "Person"


def test_log_line_in_property_timezone():
    d = Detection(type="vehicle", subtype="truck", color="blue", make="ford", model="f150", zone="garage",
                  confidence=0.9, source="fallback")
    assert render_log(d, TS, TZ) == "Blue Ford F150 spotted at garage, 12:00."


def test_alert_line_and_unverified_suffix():
    a = Alert(id="a001", rule_id="person_loitering", severity="HIGH", entity_id="person_1", zone="main_gate",
              visit_no=1, message="Person loitering at main gate", suggested_action=None, frame_ids=[],
              first_ts=TS, last_ts=TS, last_notified_ts=TS)
    assert render_alert(a, TS, TZ) == "[HIGH] Person loitering at main gate, 12:00."
    a.unverified = True
    assert render_alert(a, TS, TZ) == "[HIGH] Person loitering at main gate, 12:00. (unverified)"
