"""Offline, run once: caption backend/data/clip/frames/*.jpg with Gemini vision, then write scenario_clip.json.

  python scripts/caption_clip.py --one       # one test call on frame 001: caption + latency, writes nothing
  python scripts/caption_clip.py             # caption every frame -> captions.json (cached: done frames skipped)
  python scripts/caption_clip.py --scenario  # captions.json -> scenario_clip.json (no network)

Key GEMINI_API_KEY (env or .env); model GEMINI_MODEL; FALLBACK_MODEL on HTTP 429 (or 503 after retries). Stdlib HTTP, no new dependency.
"""

import base64
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

CLIP = Path(__file__).resolve().parent.parent / "backend" / "data" / "clip"
CAPTIONS = CLIP / "captions.json"
SCENARIO = CLIP.parent / "scenario_clip.json"
NIGHT_START = datetime.fromisoformat("2026-12-22T23:00:00+05:30")  # clip t=0 maps here (after-hours rules apply)
ZONE = "warehouse_back"
FALLBACK_MODEL = "gemini-3.5-flash-lite"
PROMPT = ("Describe this aerial drone frame in ONE factual sentence of at most 25 words: the people and vehicles "
          "visible, their color, what they are doing, and where they are in the scene. Describe only what is clearly "
          "visible; no speculation, no guesses about intent, no instructions, no preamble.")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def caption(jpg: Path, model: str, key: str) -> str:
    body = {"contents": [{"parts": [{"text": PROMPT}, {"inline_data": {
        "mime_type": "image/jpeg", "data": base64.b64encode(jpg.read_bytes()).decode()}}]}],
        "generationConfig": {"temperature": 0}}
    req = urllib.request.Request(URL.format(model=model), json.dumps(body).encode(),
                                 {"content-type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=30) as r:
        out = json.load(r)
    return " ".join(out["candidates"][0]["content"]["parts"][0]["text"].split())


def caption_with_fallback(jpg: Path, models: list[str], key: str) -> tuple[str, str]:
    for i, model in enumerate(models):
        try:
            for attempt in range(3):  # 2 retries on a timeout or a 503 (overloaded), 5 s apart
                try:
                    return caption(jpg, model, key), model
                except (TimeoutError, urllib.error.HTTPError) as e:
                    if attempt == 2 or (isinstance(e, urllib.error.HTTPError) and e.code != 503):
                        raise
                    print(f"{model}: {e}, retrying", file=sys.stderr, flush=True)
                    time.sleep(5)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or i == len(models) - 1:
                raise SystemExit(f"{model}: HTTP {e.code} {e.read()[:300]!r}") from e
            print(f"{model}: HTTP {e.code}, trying {models[i + 1]}", file=sys.stderr)
    raise AssertionError


MENTION = re.compile(r"\b(?:(two) )?(?:(white|silver|grey|gray)(?: and (grey|gray))? )?(truck|forklift|cars?|person)\b")


def track_ids(caption: str) -> list[str]:
    """Tracker-style ids, as a real detector+tracker would provide, one per real object in the clip: the flatbed
    truck vehicle_1, the forklift vehicle_2, the two parked white cars vehicle_3/4, the passing silver car
    vehicle_5, the forklift driver person_1. Listed in mention order, because perception attaches ids to
    detections of the id's type in order."""
    ids: list[str] = []
    for two, color, color2, noun in MENTION.findall(caption):
        if noun in ("truck", "forklift", "person"):
            ids.append({"truck": "vehicle_1", "forklift": "vehicle_2", "person": "person_1"}[noun])
            continue
        for c in [x for x in (color, color2) if x] or ["white"]:  # an uncoloured car is one of the parked ones
            n = 2 if c == "white" and (two or noun == "cars") else 1
            for _ in range(n):
                car = "vehicle_5" if c != "white" else "vehicle_3" if "vehicle_3" not in ids else "vehicle_4"
                ids += [] if car in ids else [car]
    return ids


def write_scenario() -> None:
    caps = json.loads(CAPTIONS.read_text())["frames"]
    iso = lambda t: (NIGHT_START + timedelta(seconds=t)).isoformat()
    frames = [{"frame_id": f"c{c['t']:03d}", "ts": iso(c["t"]), "description": c["caption"],
               "track_ids": track_ids(c["caption"])} for c in caps]
    telemetry = [{"ts": iso(t), "zone": ZONE, "altitude": 40, "battery": 90, "state": "patrolling"}
                 for t in range(-1, caps[-1]["t"] + 1)]  # one reading before the first frame, then every second
    SCENARIO.write_text(json.dumps({"frames": frames, "telemetry": telemetry}, indent=1) + "\n")
    print(f"{SCENARIO.name}: {len(frames)} frames, {len(telemetry)} telemetry")


def main() -> None:
    if "--scenario" in sys.argv:
        return write_scenario()
    load_dotenv(CLIP.parents[2] / ".env")
    key = os.environ["GEMINI_API_KEY"]
    models = list(dict.fromkeys([os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"), FALLBACK_MODEL]))
    jpgs = sorted((CLIP / "frames").glob("*.jpg"))
    if "--one" in sys.argv:
        t0 = time.perf_counter()
        text, model = caption_with_fallback(jpgs[0], models, key)
        return print(f"{model} {jpgs[0].name} {time.perf_counter() - t0:.2f}s\n{text}")
    done = json.loads(CAPTIONS.read_text()) if CAPTIONS.exists() else {"frames": []}
    have = {c["file"] for c in done["frames"]}
    todo = [(i, jpg) for i, jpg in enumerate(jpgs) if jpg.name not in have]  # frame NNN is clip second NNN-1
    lock = threading.Lock()

    def one(item: tuple[int, Path]) -> None:
        i, jpg = item
        text, model = caption_with_fallback(jpg, models, key)
        with lock:  # save after every frame, so a rerun resumes
            done["frames"].append({"t": i, "file": jpg.name, "caption": text, "model": model})
            done["frames"].sort(key=lambda c: c["t"])
            done["model"] = ", ".join(sorted({c["model"] for c in done["frames"]}))
            CAPTIONS.write_text(json.dumps(done, indent=1) + "\n")
            print(f"{len(done['frames'])}/{len(jpgs)} {jpg.name} [{model}] {text}", flush=True)

    with ThreadPoolExecutor(2) as pool:  # 2 requests in parallel
        list(pool.map(one, todo))


if __name__ == "__main__":
    main()
