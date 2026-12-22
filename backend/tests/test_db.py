from pathlib import Path

from app.config import load_config
from app.db import connect
from app.pipeline import Pipeline, run_scenario
from app.sources import read_scenario

BACKEND = Path(__file__).resolve().parent.parent
CFG = load_config(BACKEND / "config" / "rules.yaml")
SCENARIO = BACKEND / "data" / "scenario.json"


def test_t13_malformed_frame_stored_in_rejected_and_later_frames_indexed():
    conn = connect()
    run_scenario(SCENARIO, CFG, conn)
    [(kind, raw, reason)] = conn.execute("SELECT kind, raw, reason FROM rejected").fetchall()
    assert (kind, '"f014"' in raw, "description" in reason) == ("frame", True, True)
    later = {r[0] for r in conn.execute("SELECT frame_id FROM frames WHERE ts > '2026-12-22T17:45'")}
    assert {"f015", "f019", "f020b", "f021", "f022"} <= later


def test_t16_alert_row_persisted_before_event_is_returned():
    conn = connect()
    p = Pipeline(CFG, conn)
    events, _ = read_scenario(SCENARIO)
    seen = 0
    for e in events:
        for kind, payload in p.process(e):
            if kind == "log":
                continue
            row = conn.execute("SELECT severity, status, last_notified_ts FROM alerts WHERE id = ?",
                               (payload.id,)).fetchone()
            assert tuple(row) == (payload.severity.value, payload.status, payload.last_notified_ts.isoformat())
            seen += 1
    assert seen == 13


def test_t20_two_runs_give_identical_db():
    dumps = []
    for _ in range(2):
        conn = connect()
        run_scenario(SCENARIO, CFG, conn)
        dumps.append(list(conn.iterdump()))
    assert dumps[0] == dumps[1] and len(dumps[0]) > 100


def test_file_db_uses_wal_and_utc_iso_text(tmp_path):
    conn = connect(tmp_path / "run.db")
    run_scenario(SCENARIO, CFG, conn)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("SELECT ts FROM frames WHERE frame_id = 'f002'").fetchone()[0] == "2026-12-22T06:30:00+00:00"
    assert conn.execute("SELECT visits FROM entities WHERE signature = 'vehicle:truck:blue:ford:f150'").fetchone()[0] == 2
