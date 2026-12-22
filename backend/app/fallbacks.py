"""Deterministic twins of the AI nodes: keyword perception (ARCH §6.3) and post-processing shared with LLM perception."""

import re
from typing import Literal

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
TOKEN = re.compile(r"[a-z0-9]{1,20}")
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
    for typ in _track_types(fused.frame.track_ids):
        types.setdefault(typ, None)
    action = next((ACTIONS[w] for w in words if w in ACTIONS), Action.unknown)
    color = next((w for w in words if w in COLORS), None)
    make = next((w for w in words if w in MAKES), None)
    model = next((w for w in words if w in MODELS), None)
    owner = V if V in types else next(iter(types), None)  # colour goes to the vehicle, else first object
    fields = [{"type": typ, "action": action, "color": color if typ == owner else None,
               **({"subtype": sub, "make": make, "model": model} if typ == V else {})} for typ, sub in types.items()]
    return finalise(fields, fused, zones, "fallback")


def finalise(fields: list[dict], fused: FusedFrame, zones: dict[str, Zone],
             source: Literal["llm", "fallback"]) -> list[Detection]:
    """Shared by LLM and fallback perception: vocab filter, zone, track ids, evidence-based confidence."""
    text = normalise(fused.frame.description)
    words = set(re.findall(r"[a-z0-9]+", text))
    text_zone, hedged = _last_zone(text, zones), any(h in text for h in HEDGES)
    tracks = _track_types(fused.frame.track_ids)
    fields = fields + [{"type": t} for t in tracks if all(f["type"] != t for f in fields)]
    out = []
    for f in fields:
        d = _vocab(f)
        d["zone"] = f.get("zone") if f.get("zone") in zones else text_zone or fused.drone_zone
        d["track_id"] = tracks[d["type"]].pop(0) if tracks.get(d["type"]) else None
        named = {"color": d["color"] in words, "make": d["make"] in words, "model": d["model"] in words,
                 "action": any(ACTIONS.get(w) == d["action"] for w in words),
                 "subtype": any(NOUNS.get(w, (None, None))[1] == d["subtype"] for w in words)}
        filled = [k for k in named if d[k] not in (None, Action.unknown)]
        lit = sum(named[k] for k in filled)
        extra = (d["track_id"] is not None) + bool(text_zone and d["zone"] == text_zone)
        out.append(Detection(**d, confidence=_confidence(lit + extra, len(filled) - lit, hedged), source=source))
    return out


def _vocab(f: dict) -> dict:
    """Free-text fields must be one vocab-like token (LLM output can't smuggle text); a model implies make, subtype."""
    def token(v: str | None) -> str | None:
        v = normalise(v).strip() if v else None
        return v if v and TOKEN.fullmatch(v) else None

    typ, color = ObjType(f["type"]), token(f.get("color"))
    d = {"type": typ, "action": f.get("action") or Action.unknown, "color": color if color in COLORS else None,
         "subtype": None, "make": None, "model": None}
    if typ == V:
        model = token(f.get("model"))
        model_make, model_sub = MODELS.get(model, (None, None))
        d |= {"subtype": f.get("subtype") or model_sub, "make": token(f.get("make")) or model_make, "model": model}
    return d


def _track_types(track_ids: list[str]) -> dict[ObjType, list[str]]:
    """Track ids by type, from the id prefix (person_1 -> person); unknown prefixes are ignored."""
    out: dict[ObjType, list[str]] = {}
    for tid in track_ids:
        prefix = tid.rsplit("_", 1)[0]
        if prefix in ObjType.__members__:
            out.setdefault(ObjType(prefix), []).append(tid)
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
