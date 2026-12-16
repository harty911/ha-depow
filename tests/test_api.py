"""Decoding of the raw DPs: plain functions, so plain tests, without HA."""

import pytest

from custom_components.depow.api import parse_charge_mode, parse_metrics, parse_status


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


@pytest.mark.parametrize(("raw", "expected"), [("WORKING", "working"), ("NEW_STATE", None), (None, None)])
def test_status(raw: str | None, expected: str | None) -> None:
    assert parse_status({"109": raw}) == expected


def test_charge_mode() -> None:
    assert parse_charge_mode({"151": '{"m":2}'}) == {"m": 2}
    assert parse_charge_mode({"151": "[1]"}) == {}
    assert parse_charge_mode({}) == {}
