"""CLI: `run [scenario]` prints log and alert lines; `ask "<q>"` answers from the index (FR-21)."""

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from app.agent import SUGGESTED, answer, answer_fallback, summarise
from app.config import Config, load_config
from app.db import connect
from app.llm import LLM, make_llm
from app.pipeline import Event, run_scenario
from app.render import render_alert

BACKEND = Path(__file__).resolve().parent.parent
SCENARIO = BACKEND / "data" / "scenario.json"
RULES = BACKEND / "config" / "rules.yaml"

app = typer.Typer(add_completion=False)


def _build(scenario: Path, llm: LLM | None = None) -> tuple[Config, sqlite3.Connection, list[tuple[datetime, Event]]]:
    """Index the scenario into an in-memory DB (fast and deterministic, no stale file)."""
    cfg, conn = load_config(RULES), connect()
    return cfg, conn, run_scenario(scenario, cfg, conn, llm)


@app.command()
def run(scenario: Annotated[Path, typer.Argument()] = SCENARIO,
        llm: Annotated[bool, typer.Option("--llm", help="Use the LLM (cache first); default is fully offline")] = False,
        write_cache: Annotated[bool, typer.Option("--write-cache", help="Save new LLM answers to the cache")] = False,
        ) -> None:
    model = None
    if llm:
        load_dotenv()
        model = make_llm(load_config(RULES).perception, write_cache)
    cfg, conn, out = _build(scenario, model)
    for ts, (kind, p) in out:
        if kind == "enriched":
            typer.echo(f"[{p.enrichment_source}]   {p.id} {p.explanation or ''} Suggested: {p.suggested_action}")
        elif kind == "log":
            typer.echo(f"[{p.source}] {p.text}")
        else:  # rules decide alerts
            typer.echo(f"[rule] {render_alert(p, ts, cfg.property.timezone)}" + ("" if kind == "alert" else f" ({kind})"))
    for kind, raw, reason in conn.execute("SELECT kind, raw, reason FROM rejected ORDER BY id"):
        typer.echo(f"[rejected] {kind} {json.loads(raw).get('frame_id', '?')}: {reason}")
    s = summarise(conn, model)
    typer.echo(f"[{s.source}] Summary: {s.text}")
    if write_cache:  # the UI's suggested questions answer from the cache too
        for q in SUGGESTED:
            a = answer(conn, q, cfg.property.timezone, model)
            typer.echo(f"[{a.source}] Q: {q} A: {a.text}")
    if model:
        typer.echo(f"live LLM calls: {model.calls}")


@app.command()
def ask(question: str, scenario: Annotated[Path, typer.Option()] = SCENARIO) -> None:
    cfg, conn, _ = _build(scenario)
    a = answer_fallback(conn, question, cfg.property.timezone)
    cited = f" [frames: {', '.join(a.cited_frame_ids)}]" if a.cited_frame_ids else ""
    typer.echo(f"[{a.source}] {a.text}{cited}")


if __name__ == "__main__":
    app()
