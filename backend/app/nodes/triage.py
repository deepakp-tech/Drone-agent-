"""Triage enrichment (ARCH §6.7): explains an alert after it was persisted and emitted.

Input is structured fields only (never frame text). It may change explanation, suggested_action,
enrichment_source and enrichment_model (never `source`, which describes the rule-written message);
whether the alert exists, its severity and its message stay with the rules. On failure the template stays.
"""

import json
import re

from pydantic import BaseModel

from app.llm import LLM, LLMUnavailable
from app.models import AIRBORNE, Alert, EntityState, Severity, TelemetryReading

VERSION = "triage-5"
SYSTEM = """You are a security analyst for a property patrolled by a drone. You get one alert as JSON.
Write a one-sentence explanation for the owner and one short suggested action (under 15 words).
Use only the given fields. Do not dispute the alert or change its severity.
Zone alerts:
- minutes_since_zone_observed is the time since the drone's previous patrol of the zone. Routine gaps are about
  10 minutes; only if it is over 15, say the zone was unwatched for that long.
- If alert.unverified is true, say the detection is low-confidence and recommend verifying it (camera recheck or
  drone hover) before dispatching anyone.
- If drone_observing_zone is true, the drone is there now: recommend a human or physical action, never a re-patrol.
  Recommend re-patrolling only a zone the drone is not at.
Drone alerts (note says the alert concerns the drone):
- If drone.state is returning, recommend completing the return to dock.
- Never recommend landing immediately unless drone.state is patrolling and drone.battery is below 10."""
SAFETY = {"low_battery", "altitude_out_of_band", "telemetry_gap"}  # about the drone: no zone, no coverage
ALERT_FIELDS = {"rule_id", "severity", "zone", "visit_no", "occurrences", "unverified", "message", "first_ts"}
ENTITY_FIELDS = {"entity_id", "type", "signature", "visits", "dwell_s", "last_confirmed_ts"}


VERIFY = "Verify with a camera recheck or drone hover before dispatching anyone."
VERIFY_WORDS = re.compile(r"verif|recheck|confirm|hover", re.IGNORECASE)
URGENT_WORDS = re.compile(r"dispatch|immediately|send security", re.IGNORECASE)


class Triage(BaseModel):  # no maxLength: Groq strict decoding doesn't enforce it, it rejects the reply after
    explanation: str
    suggested_action: str


def enrich(alert: Alert, entity: EntityState | None, minutes_since_zone_observed: float | None,
           drone: TelemetryReading | None, llm: LLM) -> None:
    """Updates the alert in place; when the LLM is unavailable the template action stays (`fallback`).
    drone is the latest telemetry reading (state, battery, zone)."""
    if alert.rule_id in SAFETY:
        data = {"alert": alert.model_dump(mode="json", include=ALERT_FIELDS - {"zone", "unverified"}),
                "drone": drone.model_dump(mode="json", include={"state", "battery"}) if drone else None,
                "note": "This alert concerns the drone itself."}
    else:
        data = {"alert": alert.model_dump(mode="json", include=ALERT_FIELDS),
                "entity": entity.model_dump(mode="json", include=ENTITY_FIELDS) if entity else None,
                "minutes_since_zone_observed": minutes_since_zone_observed,
                "drone_observing_zone": bool(drone and drone.state in AIRBORNE and drone.zone == alert.zone)}
    try:
        t, name = llm.structured("triage", VERSION, SYSTEM, json.dumps(data, sort_keys=True), Triage)
    except LLMUnavailable:
        alert.enrichment_source = "fallback"
        return
    action, alert.action_guarded = guard_action(t.suggested_action, alert)
    alert.explanation, alert.suggested_action, alert.enrichment_source = t.explanation, action, "llm"
    alert.enrichment_model = name


def guard_action(action: str, alert: Alert) -> tuple[str, bool]:
    """Deterministic check on the LLM's action; alert.suggested_action is still the rule's template here.
    Unverified -> must say verify first; LOW -> no urgent dispatch. Returns (action, replaced)."""
    if alert.unverified and not VERIFY_WORDS.search(action):
        return VERIFY, True
    if alert.severity == Severity.low and URGENT_WORDS.search(action):
        return alert.suggested_action or action, True
    return action, False
