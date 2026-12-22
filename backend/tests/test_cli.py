from typer.testing import CliRunner

from app.cli import app

runner = CliRunner()


def test_run_prints_prd_sample_lines_with_source_tags():
    out = runner.invoke(app, ["run"]).output.splitlines()
    assert "[fallback] Blue Ford F150 spotted at garage, 12:00." in out
    assert "[fallback] Blue Ford F150 spotted at garage, 12:10." in out  # "blue truck" frame, merged entity name
    assert "[fallback] Blue Ford F150 spotted at main gate, 12:20." in out  # "F150 exits"
    assert "[rule] [MEDIUM] Person loitering at main gate, 22:55." in out
    assert "[rule] [HIGH] Person loitering at main gate, 00:01. (alert_update)" in out
    assert "[rule] [HIGH] Drone telemetry lost, 23:52. (resolved)" in out
    assert any(line.startswith("[rejected] frame f014:") for line in out)


def test_ask_prints_one_line_with_citations():
    r = runner.invoke(app, ["ask", "How many times did the truck come in?"])
    assert r.exit_code == 0
    assert r.output == "[fallback] Blue Ford F150 came in 2 times: 11:55, 17:30. [frames: f001, f005]\n"
    assert runner.invoke(app, ["ask", "Did a helicopter land?"]).output == \
        "[fallback] I can't answer that from the data.\n"


def test_alert_lines_are_tagged_rule():
    out = runner.invoke(app, ["run"]).output.splitlines()
    assert not [line for line in out if line.startswith(("[template]", "[llm] ["))]
