from datetime import time
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from app.config import load_config

RULES = Path(__file__).resolve().parent.parent / "config" / "rules.yaml"


def test_default_rules_load():
    cfg = load_config(RULES)
    assert cfg.property.ops_day_start == time(5, 0)
    assert cfg.property.night_hours.start == time(23, 0)
    assert cfg.tracking.absent_close_min > 0
    assert cfg.alerts.re_notify_min == 60
    assert 0 < cfg.perception.unverified_below < 1
    assert cfg.zones["warehouse_back"].restricted
    assert cfg.zones["main_gate"].pos == (120, 10) and cfg.property.dock == (0, 0)
    assert cfg.zones["street"].pos is None and not cfg.zones["street"].restricted  # clip-only zone, off the site map


def _mutated(path, mutate):
    data = yaml.safe_load(RULES.read_text())
    mutate(data)
    path.write_text(yaml.safe_dump(data))
    return path


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(surprise=1),                                     # unknown top-level key
    lambda d: d["alerts"].update(cooldown_s=900),                       # unknown nested key
    lambda d: d["rules"]["low_battery"].update(threshold=20),           # unknown rule key
    lambda d: d["rules"].update(made_up_rule={"enabled": True}),        # unknown rule
    lambda d: d["property"]["night_hours"].update(start="25:00"),       # bad time
    lambda d: d["property"].update(timezone="Mars/Olympus"),            # bad timezone
    lambda d: d.update(zones={}),                                       # no zones
    lambda d: d["rules"]["low_battery"].update(severity="URGENT"),      # bad severity
    lambda d: d["tracking"].pop("absent_close_min"),                    # missing key
    lambda d: d["zones"]["garage"].update(pos=[60]),                    # position is not [x, y]
    lambda d: d["property"].pop("dock"),                                # no dock position
])
def test_bad_config_fails(tmp_path, mutate):
    with pytest.raises(ValidationError):
        load_config(_mutated(tmp_path / "rules.yaml", mutate))


def test_invalid_yaml_fails(tmp_path):
    p = tmp_path / "rules.yaml"
    p.write_text("property: [unclosed\n")
    with pytest.raises(yaml.YAMLError):
        load_config(p)
