"""Offline, run once: boxes for backend/data/clip/frames/*.jpg with Gemini vision, then a simple IoU tracker.

  python scripts/detect_clip.py --one       # one test call on frame 001: JSON + latency, writes nothing
  python scripts/detect_clip.py             # every frame -> detections.json (saved after each; done frames skipped)
  python scripts/detect_clip.py --scenario  # detections.json -> scenario_clip.json (track_ids + objects), tracks.json

Model GEMINI_MODEL (default gemini-3.8-flash), gemini-3.5-flash-lite on 503/429; 2 requests in parallel.
"""

import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from caption_clip import (  # same Gemini call, retries and fallback
    CLIP,
    FALLBACK_MODEL,
    SCENARIO,
    caption_with_fallback,
)
from dotenv import load_dotenv

DETECTIONS = CLIP / "detections.json"
TRACKS = CLIP / "tracks.json"  # served at /clip/tracks.json for the video overlay
IOU_MIN = 0.2  # same label and IoU >= this with a box from the last MAX_AGE frames -> same track id
MAX_AGE = 3
OVERLAY = CLIP / "overlay.json"  # hand-set restricted outline, [x, y] in 0-1000
TIMEOUT_S = 90  # 3.8-flash took ~60 s per frame for captions
PROMPT = """You are an object detector for an aerial drone frame. Return JSON only, exactly this shape:
{"caption": "<one factual sentence, at most 25 words: people and vehicles, color, action, location>",
 "objects": [{"label": "person|car|truck|van|forklift|other", "color": "<one lowercase word or null>",
              "box_2d": [ymin, xmin, ymax, xmax], "confidence": <0..1>}]}
box_2d is normalised to 0-1000. One entry per clearly visible person or vehicle; skip buildings, signs and road
markings. No speculation, no guesses about intent, no instructions, no text outside the JSON."""


def detect(jpg, models, key):  # type: ignore[no-untyped-def]
    text, model = caption_with_fallback(jpg, models, key, prompt=PROMPT, json_out=True, timeout=TIMEOUT_S)
    return json.loads(text), model


def iou(a: list[int], b: list[int]) -> float:
    """Boxes [ymin, xmin, ymax, xmax]."""
    h = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    w = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = h * w
    area = lambda x: (x[2] - x[0]) * (x[3] - x[1])
    return inter / (area(a) + area(b) - inter) if inter else 0.0


def inside(x: float, y: float, poly: list[list[int]]) -> bool:
    """Ray casting point-in-polygon."""
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def track(frames: list[dict], overlay: dict) -> list[list[dict]]:
    """Greedy IoU tracker: highest-confidence boxes pick first, each matched to the best same-label box seen in the
    last MAX_AGE frames (no motion model); an unmatched box opens a new id (truck_1, car_2, ...). Zone = the overlay
    zone if the box centre is inside the outline, else "street". Nothing is dropped."""
    counts: dict[str, int] = {}
    last: dict[str, tuple[int, dict]] = {}  # track id -> (frame index, latest object)
    out = []
    for n, f in enumerate(frames):
        cur, free = [], [o for i, o in last.values() if n - i <= MAX_AGE]
        for o in sorted(f["objects"], key=lambda o: -o["confidence"]):
            best = max((p for p in free if p["label"] == o["label"]), key=lambda p: iou(p["box"], o["box_2d"]),
                       default=None)
            if best and iou(best["box"], o["box_2d"]) >= IOU_MIN:
                free.remove(best)
                tid = best["track_id"]
            else:
                counts[o["label"]] = counts.get(o["label"], 0) + 1
                tid = f"{o['label']}_{counts[o['label']]}"
            y0, x0, y1, x1 = o["box_2d"]
            zone = overlay["zone"] if inside((x0 + x1) / 2, (y0 + y1) / 2, overlay["polygon"]) else "street"
            cur.append({"label": o["label"], "color": o.get("color"), "box": o["box_2d"],
                        "confidence": o["confidence"], "track_id": tid, "zone": zone})
        out.append(cur)
        last |= {o["track_id"]: (n, o) for o in cur}
    return out


def write_scenario() -> None:
    """Adds `objects` and `track_ids` to the frames caption_clip.py wrote (descriptions stay for the UI and FTS)."""
    scenario = json.loads(SCENARIO.read_text())
    tracked = track(json.loads(DETECTIONS.read_text())["frames"], json.loads(OVERLAY.read_text()))
    for frame, objects in zip(scenario["frames"], tracked, strict=True):
        frame["objects"], frame["track_ids"] = objects, [o["track_id"] for o in objects]
    SCENARIO.write_text(json.dumps(scenario, indent=1) + "\n")
    det = json.loads(DETECTIONS.read_text())  # the UI overlay reads the same tracked boxes
    TRACKS.write_text(json.dumps({"model": det["model"], "frames": [
        {"t": f["t"], "objects": objs} for f, objs in zip(det["frames"], tracked, strict=True)]}, indent=1) + "\n")
    ids = sorted({o["track_id"] for objs in tracked for o in objs})
    print(f"{SCENARIO.name}: {len(tracked)} frames, {len(ids)} tracks: {', '.join(ids)}")


def main() -> None:
    if "--scenario" in sys.argv:
        return write_scenario()
    load_dotenv(CLIP.parents[2] / ".env")
    key = os.environ["GEMINI_API_KEY"]
    models = list(dict.fromkeys([os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"), FALLBACK_MODEL]))
    jpgs = sorted((CLIP / "frames").glob("*.jpg"))
    if "--one" in sys.argv:
        t0 = time.perf_counter()
        out, model = detect(jpgs[0], models, key)
        return print(f"{model} {jpgs[0].name} {time.perf_counter() - t0:.2f}s\n{json.dumps(out, indent=1)}")
    done = json.loads(DETECTIONS.read_text()) if DETECTIONS.exists() else {"frames": []}
    have = {f["file"] for f in done["frames"]}
    lock = threading.Lock()

    def one(item):  # type: ignore[no-untyped-def]
        i, jpg = item  # frame NNN is clip second NNN-1
        out, model = detect(jpg, models, key)
        with lock:  # save after every frame, so a rerun resumes
            done["frames"].append({"t": i, "file": jpg.name, "model": model, **out})
            done["frames"].sort(key=lambda f: f["t"])
            done["model"] = ", ".join(sorted({f["model"] for f in done["frames"]}))
            DETECTIONS.write_text(json.dumps(done, indent=1) + "\n")
            print(f"{len(done['frames'])}/{len(jpgs)} {jpg.name} [{model}] {len(out['objects'])} objects", flush=True)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(one, [(i, j) for i, j in enumerate(jpgs) if j.name not in have]))


if __name__ == "__main__":
    main()
