"""Decoding of the raw DPs: plain functions, so plain tests, without HA."""

import pytest

from custom_components.depow.api import STATUSES, WORK_STATES, parse_charge_mode, parse_metrics, parse_status


def test_metrics() -> None:
    """Values recorded on a real charge."""
    metrics = parse_metrics({"102": '{"L1":[2110,92,19],"t":120,"p":19,"e":129}'})
    assert metrics == pytest.approx(
        {"temperature": 12.0, "power": 1.9, "energy": 12.9, "voltage_l1": 211.0, "current_l1": 9.2}
    )


# One test per line: the charger may send anything, we must never crash
@pytest.mark.parametrize("raw", [{}, {"102": None}, {"102": "not json"}, {"102": "{}"}, {"102": '{"L1":[],"t":"x"}'}])
def test_bad_metrics(raw: dict) -> None:
    assert parse_metrics(raw) == {}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(300, "working"), (204, "pause"), (201, "stop"), (507, "errorpause"), (999, None), ("300", None), ([1], None), (None, None)],
)
def test_status(raw, expected: str | None) -> None:
    assert parse_status({"101": raw}) == expected


def test_work_states_are_statuses() -> None:
    """A typo in the table would give the enum sensor a state it does not allow."""
    assert set(WORK_STATES.values()) <= set(STATUSES)


def test_status_ignores_debug_dp() -> None:
    """Seen for 6 h on the real charger: DP 109 stuck on PAUSE while charging at 6 A."""
    assert parse_status({"101": 300, "109": "PAUSE"}) == "working"


def test_charge_mode() -> None:
    assert parse_charge_mode({"151": '{"m":2}'}) == {"m": 2}
    assert parse_charge_mode({"151": "[1]"}) == {}
    assert parse_charge_mode({}) == {}
