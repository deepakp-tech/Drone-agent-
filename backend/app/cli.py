"""CLI: `run [scenario]` prints log and alert lines; `ask "<q>"` answers from the index (FR-21)."""

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer

from app.agent import answer_fallback
from app.config import Config, load_config
from app.db import connect
from app.pipeline import Event, run_scenario
from app.render import render_alert

BACKEND = Path(__file__).resolve().parent.parent
SCENARIO = BACKEND / "data" / "scenario.json"
RULES = BACKEND / "config" / "rules.yaml"

app = typer.Typer(add_completion=False)


def _build(scenario: Path) -> tuple[Config, sqlite3.Connection, list[tuple[datetime, Event]]]:
    """Index the scenario into an in-memory DB (fast and deterministic, no stale file)."""
    cfg, conn = load_config(RULES), connect()
    return cfg, conn, run_scenario(scenario, cfg, conn)


@app.command()
def run(scenario: Annotated[Path, typer.Argument()] = SCENARIO) -> None:
    cfg, conn, out = _build(scenario)
    for ts, (kind, p) in out:
        line = p.text if kind == "log" else render_alert(p, ts, cfg.property.timezone)
        typer.echo(f"[{p.source}] {line}" + (f" ({kind})" if kind in ("alert_update", "resolved") else ""))
    for kind, raw, reason in conn.execute("SELECT kind, raw, reason FROM rejected ORDER BY id"):
        typer.echo(f"[rejected] {kind} {json.loads(raw).get('frame_id', '?')}: {reason}")


@app.command()
def ask(question: str, scenario: Annotated[Path, typer.Option()] = SCENARIO) -> None:
    cfg, conn, _ = _build(scenario)
    a = answer_fallback(conn, question, cfg.property.timezone)
    cited = f" [frames: {', '.join(a.cited_frame_ids)}]" if a.cited_frame_ids else ""
    typer.echo(f"[{a.source}] {a.text}{cited}")


if __name__ == "__main__":
    app()
