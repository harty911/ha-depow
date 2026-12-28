"""Shared fixtures. pytest loads this file by itself, and gives a fixture to
every test that has an argument of the same name.
"""

import asyncio
from collections.abc import Callable
import time
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

# Must be imported here: the test plugin has its own "custom_components" package
import custom_components.depow  # noqa: F401
from custom_components.depow.const import DOMAIN

ENTRY_DATA = {
    "host": "192.0.2.10",
    "device_id": "device123",
    "local_key": "the_local_key",
    "protocol_version": "3.5",
}


class FakeCharger:
    """Stands for the charger AND for tinytuya.Device: no network involved.

    Only the lowest layer is replaced, so the tests run our real code,
    including the thread of api.py.
    """

    def __init__(self) -> None:
        self.host = ENTRY_DATA["host"]
        self.local_key = ENTRY_DATA["local_key"]
        self.online = True
        self.refused: set[str] = set()  # DPs whose writes are ignored
        self.writes: list[dict[str, Any]] = []
        self.dps: dict[str, Any] = {
            "101": 202,
            "102": '{"L1":[2110,92,19],"L2":[0,0,0],"L3":[0,0,0],"t":120,"p":19,"d":233950,"e":129}',
            "109": "WAIT",
            "150": 20,
            "151": '{"m":2,"dt":0,"ss":"01:00","se":"07:25"}',
        }

    def connect(self, device_id: str, host: str, local_key: str, version: float) -> "FakeDevice":
        """Called in place of tinytuya.Device(...)."""
        return FakeDevice(self, host, local_key)


class FakeDevice:
    """One connection, with the tinytuya methods that we use."""

    def __init__(self, charger: FakeCharger, host: str, local_key: str) -> None:
        self._charger, self._host, self._key = charger, host, local_key
        self._inbox: list[dict[str, Any]] = []

    def _error(self) -> dict[str, Any] | None:
        if not self._charger.online or self._host != self._charger.host:
            return {"Error": "Device Unreachable", "Err": "905"}
        if self._key != self._charger.local_key:
            return {"Error": "Check device key or version", "Err": "914"}
        return None

    def status(self, nowait: bool = False) -> dict[str, Any] | None:
        answer = self._error() or {"dps": dict(self._charger.dps)}
        if not nowait:
            return answer
        self._inbox.append(answer)
        return None

    def receive(self) -> dict[str, Any] | None:
        time.sleep(0.02)
        return self._error() or (self._inbox.pop(0) if self._inbox else None)

    def set_multiple_values(self, dps: dict[str, Any], nowait: bool = False) -> None:
        self._charger.writes.append(dps)
        for dp, value in dps.items():
            if dp in self._charger.refused:
                continue
            if dp == "140":  # start/stop is never reported, only its effect is
                self._charger.dps["101"] = 300 if value else 204
                self._charger.dps["109"] = "WORKING" if value else "PAUSE"
            else:
                self._charger.dps[dp] = value

    def heartbeat(self, nowait: bool = False) -> None: ...
    def close(self) -> None: ...
    def set_socketTimeout(self, value: float) -> None: ...
    def set_socketRetryLimit(self, value: int) -> None: ...
    def set_socketPersistent(self, value: bool) -> None: ...


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """HA ignores custom_components in tests unless we ask for it."""


@pytest.fixture
def charger():
    fake = FakeCharger()
    with patch("custom_components.depow.api.tinytuya.Device", fake.connect):
        yield fake


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """An entry stored in HA, not started yet."""
    entry = MockConfigEntry(
        domain=DOMAIN, title="Depow charger", unique_id=ENTRY_DATA["device_id"], data=dict(ENTRY_DATA)
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def fast_retry(monkeypatch) -> None:
    """Reconnect after 0.1 s instead of 5."""
    monkeypatch.setattr("custom_components.depow.api.MIN_BACKOFF", 0.1)


@pytest.fixture
async def running(hass: HomeAssistant, charger: FakeCharger, entry: MockConfigEntry):
    """The same entry, started, then stopped after the test."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    if entry.state.recoverable:
        await hass.config_entries.async_unload(entry.entry_id)


async def wait_for(hass: HomeAssistant, condition: Callable[[], bool]) -> None:
    """Wait for the client's thread to do its work. Fails after 3 s."""
    async with asyncio.timeout(3):
        while not condition():
            await asyncio.sleep(0.02)
            await hass.async_block_till_done()
