from datetime import UTC, datetime, timedelta

import pytest

from app.clock import SimClock

T0 = datetime(2026, 12, 22, 6, 0, tzinfo=UTC)


def test_advance_forward_and_equal():
    c = SimClock()
    c.advance(T0)
    c.advance(T0)  # ties are allowed (telemetry and frame at the same ts)
    c.advance(T0 + timedelta(seconds=1))
    assert c.now() == T0 + timedelta(seconds=1)


def test_advance_backwards_raises():
    c = SimClock(T0)
    with pytest.raises(ValueError):
        c.advance(T0 - timedelta(seconds=1))
    assert c.now() == T0
