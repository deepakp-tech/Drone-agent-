"""Deterministic twins of the AI nodes. T03: keyword perception (ARCH §6.3 fallback path)."""

import re

from app.config import Zone
from app.models import Action, Detection, ObjType, Subtype
from app.nodes.fusion import FusedFrame

V = ObjType.vehicle
COLORS = {"blue", "red", "green", "yellow", "black", "white", "silver", "grey", "dark"}  # "gray" -> "grey"
MAKES = {"ford"}
MODELS = {"f150": ("ford", Subtype.truck)}  # model -> (make, subtype), both inferred
NOUNS = {
    "person": (ObjType.person, None), "man": (ObjType.person, None), "woman": (ObjType.person, None),
    "figure": (ObjType.person, None), "someone": (ObjType.person, None),
    "vehicle": (V, None), "truck": (V, Subtype.truck), "pickup": (V, Subtype.truck), "van": (V, Subtype.van),
    "car": (V, Subtype.car), "motorcycle": (V, Subtype.motorcycle),
    "bag": (ObjType.package, None), "package": (ObjType.package, None), "box": (ObjType.package, None),
}
ACTIONS = {
    **dict.fromkeys(["enter", "enters", "entering"], Action.enter),
    **dict.fromkeys(["exit", "exits", "exiting", "leaves", "leaving"], Action.exit),
    **dict.fromkeys(["standing", "stands", "waiting", "loitering"], Action.stand),
    **dict.fromkeys(["walking", "walks"], Action.walk),
    **dict.fromkeys(["parked", "parks", "parking"], Action.park),
}
HEDGES = ("possibly", "maybe", "perhaps", "might", "unclear", "hard to tell")


def normalise(text: str) -> str:
    text = re.sub(r"\bf[\s-]?150\b", "f150", text.lower())
    return re.sub(r"\bgray\b", "grey", text)


def perceive_fallback(fused: FusedFrame, zones: dict[str, Zone]) -> list[Detection]:
    text = normalise(fused.frame.description)
    words = re.findall(r"[a-z0-9]+", text)
    types: dict[ObjType, Subtype | None] = {}  # in order of first mention; value = literal subtype
    for w in words:
        if w in NOUNS:
            typ, sub = NOUNS[w]
            types[typ] = types.get(typ) or sub
        elif w in MODELS:
            types.setdefault(V, None)
    tracks: dict[ObjType, str] = {}
    for tid in fused.frame.track_ids:  # "person_1" -> person
        prefix = tid.rsplit("_", 1)[0]
        if prefix in ObjType.__members__:
            types.setdefault(ObjType(prefix), None)
            tracks.setdefault(ObjType(prefix), tid)

    action = next((ACTIONS[w] for w in words if w in ACTIONS), Action.unknown)
    text_zone = _last_zone(text, zones)
    hedged = any(h in text for h in HEDGES)
    color = next((w for w in words if w in COLORS), None)
    make = next((w for w in words if w in MAKES), None)
    model = next((w for w in words if w in MODELS), None)
    owner = V if V in types else next(iter(types), None)  # colour goes to the vehicle, else first object
    sub = types.get(V)
    model_make, model_sub = MODELS.get(model, (None, None))
    vehicle = {"subtype": sub or model_sub, "make": make or model_make, "model": model}
    v_literal = sum(x is not None for x in (sub, make, model))
    v_inferred = (make is None and model_make is not None) + (sub is None and model_sub is not None)

    out = []
    for typ in types:
        d = {"type": typ, "action": action, "zone": text_zone or fused.drone_zone, "track_id": tracks.get(typ),
             "color": color if typ == owner else None, **(vehicle if typ == V else {})}
        literal = sum(x is not None for x in (d["color"], d["track_id"], text_zone)) + (action != Action.unknown)
        literal, inferred = (literal + v_literal, v_inferred) if typ == V else (literal, 0)
        out.append(Detection(**d, confidence=_confidence(literal, inferred, hedged), source="fallback"))
    return out


def _confidence(literal: int, inferred: int, hedged: bool) -> float:
    """Evidence-based: each literally matched field adds more than an inferred one; hedging halves it."""
    c = min(0.95, 0.5 + 0.1 * literal + 0.05 * inferred)
    return round(c * 0.5 if hedged else c, 2)


def _last_zone(text: str, zones: dict[str, Zone]) -> str | None:
    """The last zone mentioned is the destination: "enters the gate and parks at garage" -> garage."""
    best, best_end = None, -1
    for name, zone in zones.items():
        for phrase in [name.replace("_", " "), *zone.aliases]:
            for m in re.finditer(rf"\b{re.escape(phrase)}\b", text):
                if m.end() > best_end:
                    best, best_end = name, m.end()
    return best
