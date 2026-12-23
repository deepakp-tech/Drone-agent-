"""Offline, run once: caption backend/data/clip/frames/*.jpg with Gemini vision, then write scenario_clip.json.

  python scripts/caption_clip.py --one       # one test call on frame 001: caption + latency, writes nothing
  python scripts/caption_clip.py             # caption every frame -> captions.json (cached: done frames skipped)
  python scripts/caption_clip.py --scenario  # captions.json -> scenario_clip.json (no network); then
                                             # detect_clip.py --scenario adds boxes and track ids

Key GEMINI_API_KEY (env or .env); model GEMINI_MODEL; FALLBACK_MODEL on HTTP 429 (or 503 after retries). Stdlib HTTP, no new dependency.
"""

import base64
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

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


def caption(jpg: Path, model: str, key: str, prompt: str = PROMPT, json_out: bool = False, timeout: float = 30) -> str:
    """One frame, one call. json_out: ask for a JSON response (detect_clip.py); returns the raw text."""
    gen = {"temperature": 0, **({"responseMimeType": "application/json"} if json_out else {})}
    body = {"contents": [{"parts": [{"text": prompt}, {"inline_data": {
        "mime_type": "image/jpeg", "data": base64.b64encode(jpg.read_bytes()).decode()}}]}],
        "generationConfig": gen}
    req = urllib.request.Request(URL.format(model=model), json.dumps(body).encode(),
                                 {"content-type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.load(r)
    text = out["candidates"][0]["content"]["parts"][0]["text"]
    return text if json_out else " ".join(text.split())


def caption_with_fallback(jpg: Path, models: list[str], key: str, **kw: Any) -> tuple[str, str]:
    """2 retries on a timeout or a 503, then the next model (also on a 429); kw goes to caption()."""
    for i, model in enumerate(models):
        try:
            for attempt in range(3):  # 5 s apart
                try:
                    return caption(jpg, model, key, **kw), model
                except (TimeoutError, urllib.error.HTTPError) as e:
                    if attempt == 2 or (isinstance(e, urllib.error.HTTPError) and e.code != 503):
                        raise
                    print(f"{model}: {e}, retrying", file=sys.stderr, flush=True)
                    time.sleep(5)
        except TimeoutError as e:
            if i == len(models) - 1:
                raise SystemExit(f"{model}: timed out 3 times") from e
            print(f"{model}: timed out, trying {models[i + 1]}", file=sys.stderr, flush=True)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or i == len(models) - 1:
                raise SystemExit(f"{model}: HTTP {e.code} {e.read()[:300]!r}") from e
            print(f"{model}: HTTP {e.code}, trying {models[i + 1]}", file=sys.stderr)
    raise AssertionError


def write_scenario() -> None:
    caps = json.loads(CAPTIONS.read_text())["frames"]
    iso = lambda t: (NIGHT_START + timedelta(seconds=t)).isoformat()
    frames = [{"frame_id": f"c{c['t']:03d}", "ts": iso(c["t"]), "description": c["caption"]} for c in caps]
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
