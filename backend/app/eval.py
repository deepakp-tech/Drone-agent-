"""Eval harness (T10). `python -m app.eval [--offline] [--budget N]` writes data/eval_results.json.

- Perception per field, LLM vs regex, on data/scenario_noisy.json against hand labels (data/labels_noisy.json).
- Alert precision/recall against the labelled alerts, matched on (rule_id, first frame, severity), for the LLM run,
  the regex run and an oracle run (perfect perception from the labels: what the tracker and rules alone get).
- Q&A accuracy on the demo scenario: the 6 suggested questions plus 6 more, agent vs fallback router.
- p50 latency and live LLM calls. Live calls are capped by --budget and every answer goes to the committed cache,
  so a rerun is free. Triage and Summary are not run: they change no alert, and the budget goes to perception and Q&A.
Latency uses time.perf_counter: it measures the harness, never feeds pipeline logic.
"""

import json
import re
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Annotated, Any

import typer
from dotenv import load_dotenv

from app.agent import CANT, SUGGESTED, answer, answer_fallback, ask_agent
from app.config import Config, load_config
from app.db import connect
from app.llm import CACHE, LLM, make_llm
from app.models import Frame
from app.nodes.perception import DetectionList
from app.pipeline import Pipeline, run_scenario
from app.sources import read_scenario

DATA = Path(__file__).resolve().parent.parent / "data"
RULES = DATA.parent / "config" / "rules.yaml"
NOISY, LABELS, OUT = DATA / "scenario_noisy.json", DATA / "labels_noisy.json", DATA / "eval_results.json"
FIELDS = ("type", "subtype", "color", "make", "action", "zone")
QUESTIONS: list[tuple[str, str | None]] = [  # (question, regex a correct answer matches); None = must be can't-answer
    (SUGGESTED[0], r"(?=.*person)(?=.*truck)(?=.*van)"),
    (SUGGESTED[1], r"\b(2|two)\b|twice"),
    (SUGGESTED[2], r"\b(7|seven)\b|18:30"),  # the count, or the full list (18:30 is the last truck event)
    (SUGGESTED[3], r"\b(5|five)\b|(?=.*loiter)(?=.*battery)(?=.*telemetry)(?=.*after hours)"),
    (SUGGESTED[4], r"\b(8|eight)\b"),
    (SUGGESTED[5], None),
    ("What color was the truck?", r"blue"),
    ("When did the van arrive?", r"02:10"),
    # zone-filtered only: a warehouse alert, and no alert from another zone or the drone
    ("Were there any alerts at the warehouse back door?",
     r"^(?!.*(main gate|altitude|battery|telemetry|entered)).*(after hours|unknown)"),
    ("How many people were seen?", r"\b(2|two)\b"),
    ("Was the drone's battery low?", r"battery"),
    ("What is the weather like?", None),
]

# Agent answers never produced because of the provider, not the agent (scored as they stand, flagged in the results):
# gpt-oss-120b over its daily limit, gpt-oss-20b rejected by Groq (native tool call), qwen3.8-27b empty answers.
QUOTA_LIMITED = {"When did the van arrive?", "Was the drone's battery low?"}


class Oracle:
    """Chat model stand-in that returns the labelled detections for a frame description."""

    def __init__(self, labels: dict[str, list[dict]]):
        frames = json.loads(NOISY.read_text())["frames"]
        self.by_text = {f["description"]: labels[f["frame_id"]] for f in frames}

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "Oracle":
        return self

    def invoke(self, messages: list[tuple[str, str]]) -> DetectionList:
        text = re.search(r"<frame>\n(.*)\n</frame>", messages[-1][1], re.DOTALL)
        return DetectionList(detections=self.by_text[text.group(1)] if text else [])


def run_noisy(cfg: Config, llm: LLM | None) -> tuple[dict[str, list[dict]], Counter, list[float]]:
    """Pipeline without Triage. Returns detections per frame, alert keys, per-frame latency (ms)."""
    conn, ms = connect(), []
    p = Pipeline(cfg, conn, llm)
    for e in read_scenario(NOISY)[0]:
        t0 = time.perf_counter()
        p.process(e)
        if isinstance(e, Frame):
            ms.append((time.perf_counter() - t0) * 1000)
    dets: dict[str, list[dict]] = {}
    for r in conn.execute("SELECT frame_id, obj_type AS type, subtype, color, make, action, zone, source, llm_model "
                          "FROM detections ORDER BY id"):
        dets.setdefault(r["frame_id"], []).append(dict(r))
    alerts = Counter((r[0], json.loads(r[1])[0], r[2]) for r in conn.execute(
        "SELECT rule_id, frame_ids, severity FROM alerts"))
    return dets, alerts, ms


def perception(pred: dict[str, list[dict]], labels: dict[str, list[dict]]) -> dict[str, float]:
    """Each labelled detection is paired with the first unused prediction of its type; an unpaired one scores 0
    on every field. `count` is the share of frames with the right number of detections."""
    hits, n, count_ok = Counter(), 0, 0
    for fid, want in labels.items():
        got = list(pred.get(fid, []))
        count_ok += len(got) == len(want)
        for w in want:
            n += 1
            if g := next((g for g in got if g["type"] == w["type"]), None):
                got.remove(g)
                hits.update(f for f in FIELDS if g[f] == w[f])
    return {**{f: round(hits[f] / n, 3) for f in FIELDS}, "count": round(count_ok / len(labels), 3)}


def alert_scores(got: Counter, expected: list[dict]) -> dict[str, float]:
    want = Counter((a["rule_id"], a["frame"], a["severity"]) for a in expected)
    tp = sum((got & want).values())
    return {"precision": round(tp / max(sum(got.values()), 1), 3), "recall": round(tp / sum(want.values()), 3),
            "tp": tp, "fp": sum(got.values()) - tp, "fn": sum(want.values()) - tp}


def qa(cfg: Config, llm: LLM) -> list[dict]:
    """Agent (cache, then live within budget) and the hybrid /ask on the LLM-run index; router on the rules-only one."""
    tz, dbs = cfg.property.timezone, {"llm": connect(), "fallback": connect()}
    run_scenario(DATA / "scenario.json", cfg, dbs["llm"], LLM([], 0, CACHE))  # cache only, as the API does
    run_scenario(DATA / "scenario.json", cfg, dbs["fallback"])
    frames = {r[0] for r in dbs["fallback"].execute("SELECT frame_id FROM frames")}
    items = []
    for q, pattern in QUESTIONS:
        t0 = time.perf_counter()
        a = ask_agent(dbs["llm"], q, tz, llm)
        t1 = time.perf_counter()
        f = answer_fallback(dbs["fallback"], q, tz)
        ms = [(t1 - t0) * 1000, (time.perf_counter() - t1) * 1000]
        h = answer(dbs["llm"], q, tz, llm)  # after the agent: its steps are cached, so no extra live calls
        ok = [(x.text == CANT) if pattern is None else (x.text != CANT and set(x.cited_frame_ids) <= frames
              and bool(re.search(pattern, x.text, re.IGNORECASE | re.DOTALL))) for x in (a, f, h)]
        items.append({"question": q, "suggested": q in SUGGESTED, "quota_limited": q in QUOTA_LIMITED, "llm_ok": ok[0], "llm_source": a.source,
                      "llm_model": a.llm_model, "fallback_ok": ok[1], "hybrid_ok": ok[2], "hybrid_source": h.source,
                      "llm_answer": a.text, "fallback_answer": f.text, "hybrid_answer": h.text,
                      "llm_ms": ms[0], "fallback_ms": ms[1]})
    return items


def p50(ms: list[float]) -> float:
    return round(statistics.median(ms), 1) if ms else 0.0


def evaluate(cfg: Config, llm: LLM) -> dict:
    labels = json.loads(LABELS.read_text())
    runs = {mode: run_noisy(cfg, m) for mode, m in
            (("llm", llm), ("fallback", None), ("oracle", LLM([("labels", Oracle(labels["frames"]))], 10**6)))}
    perception_calls = llm.calls
    items = qa(cfg, llm)
    llm_dets = [d for ds in runs["llm"][0].values() for d in ds]
    models = Counter(d["llm_model"] for d in llm_dets if d["llm_model"]) + \
        Counter(i["llm_model"] for i in items if i["llm_model"])
    return {
        "frames": len(labels["frames"]), "labelled_detections": sum(map(len, labels["frames"].values())),
        "perception": {"fields": [*FIELDS, "count"],
                       **{m: perception(runs[m][0], labels["frames"]) for m in ("llm", "fallback")}},
        "alerts": {"expected": len(labels["alerts"]),
                   **{m: alert_scores(runs[m][1], labels["alerts"]) for m in ("llm", "fallback", "oracle")}},
        "qa": {"questions": len(items), **{m: round(sum(i[f"{m}_ok"] for i in items) / len(items), 3)
                                           for m in ("llm", "fallback", "hybrid")},
               "wrong": {m: sum(not i[f"{m}_ok"] and i[f"{m}_answer"] != CANT for i in items)  # answered, but wrong
                         for m in ("llm", "fallback", "hybrid")}, "items": items},
        "latency_ms": {"perception_llm_p50": p50(runs["llm"][2]), "perception_fallback_p50": p50(runs["fallback"][2]),
                       "qa_llm_p50": p50([i["llm_ms"] for i in items]), "qa_fallback_p50": p50([i["fallback_ms"] for i in items])},
        "llm": {"budget": llm.budget, "live_calls": llm.calls, "perception_calls": perception_calls,
                "qa_calls": llm.calls - perception_calls,
                "calls_per_frame": round(perception_calls / len(labels["frames"]), 2),
                "llm_detection_share": round(sum(d["source"] == "llm" for d in llm_dets) / max(len(llm_dets), 1), 3),
                "models": dict(models)},
    }


def main(offline: Annotated[bool, typer.Option(help="Cache only, no provider calls")] = False,
         budget: Annotated[int, typer.Option(help="Most live LLM calls this run may make")] = 60) -> None:
    load_dotenv()
    cfg = load_config(RULES)
    llm = LLM([], budget, CACHE) if offline else make_llm(cfg.perception, write_cache=True)  # client waits out RPM 429s
    llm.budget = budget
    r = evaluate(cfg, llm)
    if offline and OUT.exists():  # a re-score: latency and call counts stay those of the last live run
        last = json.loads(OUT.read_text())
        r |= {k: last[k] for k in ("latency_ms", "llm")} | {"rescored_offline": True}
    OUT.write_text(json.dumps(r, indent=1) + "\n")
    p, a = r["perception"], r["alerts"]
    typer.echo("| field | LLM | regex |\n|---|---|---|")
    for f in p["fields"]:
        typer.echo(f"| {f} | {p['llm'][f]:.2f} | {p['fallback'][f]:.2f} |")
    for m in ("llm", "fallback", "oracle"):
        typer.echo(f"alerts {m}: precision {a[m]['precision']:.2f} recall {a[m]['recall']:.2f}")
    typer.echo(f"Q&A: agent {r['qa']['llm']:.2f}, router {r['qa']['fallback']:.2f}, hybrid {r['qa']['hybrid']:.2f}")


if __name__ == "__main__":
    typer.run(main)
