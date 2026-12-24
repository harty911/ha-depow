"""Life of an entry: start, values, commands, connection lost, stop."""

import json
import threading

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.depow.diagnostics import async_get_config_entry_diagnostics

from .conftest import ENTRY_DATA, wait_for

CURRENT = "number.depow_charger_charging_current"
CHARGING = "switch.depow_charger_charging"
SCHEDULED = "switch.depow_charger_scheduled_charging"
START = "time.depow_charger_schedule_start"


async def call(hass: HomeAssistant, action: str, entity_id: str, **data) -> None:
    """Same as a click in the UI."""
    await hass.services.async_call(*action.split("."), {"entity_id": entity_id, **data}, blocking=True)


@pytest.mark.parametrize(
    ("entity_id", "state"),
    [
        ("sensor.depow_charger_status", "wait"),
        ("sensor.depow_charger_power", "1.9"),
        ("sensor.depow_charger_energy", "12.9"),
        ("sensor.depow_charger_current_l1", "9.2"),
        ("binary_sensor.depow_charger_vehicle_connected", "on"),
        ("binary_sensor.depow_charger_charging", "off"),
        (CURRENT, "20"),
        (CHARGING, "off"),
        (SCHEDULED, "on"),
        (START, "01:00:00"),
    ],
)
async def test_values(hass: HomeAssistant, running, entity_id: str, state: str) -> None:
    assert hass.states.get(entity_id).state == state


async def test_charge_current(hass: HomeAssistant, charger, running) -> None:
    await call(hass, "number.set_value", CURRENT, value=16)
    assert hass.states.get(CURRENT).state == "16"  # shown at once
    await wait_for(hass, lambda: charger.writes == [{"150": 16}])


async def test_refused_value_is_corrected(hass: HomeAssistant, charger, running) -> None:
    charger.refused = {"150"}
    await call(hass, "number.set_value", CURRENT, value=16)
    await wait_for(hass, lambda: hass.states.get(CURRENT).state == "20")


async def test_current_out_of_range(hass: HomeAssistant, charger, running) -> None:
    with pytest.raises(ServiceValidationError):
        await call(hass, "number.set_value", CURRENT, value=33)
    assert charger.writes == []


async def test_start_and_stop(hass: HomeAssistant, charger, running) -> None:
    await call(hass, "switch.turn_on", CHARGING)
    await wait_for(hass, lambda: hass.states.get(CHARGING).state == "on")
    await call(hass, "switch.turn_off", CHARGING)
    await wait_for(hass, lambda: hass.states.get(CHARGING).state == "off")
    assert charger.writes == [{"140": True}, {"140": False}]


async def test_schedule_keeps_other_fields(hass: HomeAssistant, charger, running) -> None:
    """Two quick changes in the same DP: the second must not undo the first."""
    await call(hass, "time.set_value", START, time="02:30:00")
    await call(hass, "switch.turn_off", SCHEDULED)
    await wait_for(hass, lambda: len(charger.writes) == 2)
    assert json.loads(charger.dps["151"]) == {"m": 0, "dt": 0, "ss": "02:30", "se": "07:25"}


# fast_retry comes before running: the thread reads the delay when it starts
async def test_connection_lost_and_back(hass: HomeAssistant, charger, fast_retry, running) -> None:
    charger.online = False
    await wait_for(hass, lambda: hass.states.get(CURRENT).state == "unavailable")
    charger.online = True
    await wait_for(hass, lambda: hass.states.get(CURRENT).state == "20")


async def test_key_glitch_does_not_ask_for_a_key(hass: HomeAssistant, charger, fast_retry, running) -> None:
    """A failed session key negotiation looks like a wrong key: retry, no reauth."""
    good_key = charger.local_key
    charger.local_key = "another_key"  # the charger now answers 914
    await wait_for(hass, lambda: hass.states.get(CURRENT).state == "unavailable")
    charger.local_key = good_key
    await wait_for(hass, lambda: hass.states.get(CURRENT).state == "20")
    assert not hass.config_entries.flow.async_progress()


async def test_key_refused_for_good(hass: HomeAssistant, charger, fast_retry, monkeypatch, running) -> None:
    """Refused again and again: ask for a key, but keep trying meanwhile."""
    monkeypatch.setattr("custom_components.depow.api.AUTH_FAILURES_BEFORE_REAUTH", 3)
    good_key = charger.local_key
    charger.local_key = "another_key"
    await wait_for(hass, lambda: [flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()] == ["reauth"])
    charger.local_key = good_key
    await wait_for(hass, lambda: hass.states.get(CURRENT).state == "20")


async def test_charger_off_at_startup(hass: HomeAssistant, charger, entry) -> None:
    charger.online = False
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY  # HA will try again


async def test_key_glitch_at_startup(hass: HomeAssistant, charger, entry) -> None:
    """Key refused once at startup: HA retries the setup, without asking for a key."""
    good_key = charger.local_key
    charger.local_key = "another_key"
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    charger.local_key = good_key
    await hass.config_entries.async_reload(entry.entry_id)  # same as HA's next retry
    assert entry.state is ConfigEntryState.LOADED
    assert not hass.config_entries.flow.async_progress()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_key_refused_at_every_startup(hass: HomeAssistant, charger, entry, monkeypatch) -> None:
    monkeypatch.setattr("custom_components.depow.coordinator.AUTH_FAILURES_BEFORE_REAUTH", 3)
    charger.local_key = "another_key"
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    await hass.config_entries.async_reload(entry.entry_id)  # 3rd refusal in a row
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()] == ["reauth"]


async def test_unload_stops_the_thread(hass: HomeAssistant, running) -> None:
    def is_alive() -> bool:
        return any(thread.name == "depow" for thread in threading.enumerate())

    assert is_alive()
    assert await hass.config_entries.async_unload(running.entry_id)
    assert not is_alive()


async def test_diagnostics_hide_secrets(hass: HomeAssistant, running) -> None:
    text = json.dumps(await async_get_config_entry_diagnostics(hass, running))
    assert ENTRY_DATA["local_key"] not in text
    assert ENTRY_DATA["device_id"] not in text
    assert '"109": "WAIT"' in text
