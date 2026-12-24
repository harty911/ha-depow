"""The wizard, step by step, as the UI drives it."""

import asyncio
from unittest.mock import patch

import pytest

from homeassistant.config_entries import SOURCE_DHCP, SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from custom_components.depow.cloud import CloudError
from custom_components.depow.const import DOMAIN
from custom_components.depow.discovery import DiscoveredDevice

from .conftest import ENTRY_DATA, wait_for

WITHOUT_KEY = {k: v for k, v in ENTRY_DATA.items() if k != "local_key"}
CLOUD = {"region": "eu", "api_key": "id", "api_secret": "the_secret"}


@pytest.fixture
def found():
    """Devices that "answer" on the network. The test fills the list."""
    devices: list[DiscoveredDevice] = []

    async def discover(wanted_host: str | None = None) -> list[DiscoveredDevice]:
        await asyncio.sleep(0)  # like the real one, never done at once: HA shows the spinner
        return list(devices)

    with patch("custom_components.depow.config_flow.discover", discover):
        yield devices


async def open_wizard(hass: HomeAssistant, choice: str):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    return await submit(hass, result, {"next_step_id": choice})


async def submit(hass: HomeAssistant, result, data: dict):
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()
    return result


async def test_manual(hass: HomeAssistant, charger) -> None:
    result = await submit(hass, await open_wizard(hass, "manual"), ENTRY_DATA)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == ENTRY_DATA
    assert result["result"].state is ConfigEntryState.LOADED
    await hass.config_entries.async_unload(result["result"].entry_id)


@pytest.mark.parametrize(
    ("wrong", "error"),
    [({"host": "192.0.2.99"}, "cannot_connect"), ({"local_key": "wrong"}, "invalid_auth")],
)
async def test_error_then_success(hass: HomeAssistant, charger, wrong: dict, error: str) -> None:
    result = await submit(hass, await open_wizard(hass, "manual"), {**ENTRY_DATA, **wrong})
    assert result["errors"] == {"base": error}
    result = await submit(hass, result, ENTRY_DATA)  # the user can correct and go on
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_same_charger_twice(hass: HomeAssistant, charger, entry) -> None:
    result = await submit(hass, await open_wizard(hass, "manual"), ENTRY_DATA)
    assert result["reason"] == "already_configured"


async def test_key_from_the_cloud(hass: HomeAssistant, charger) -> None:
    result = await submit(hass, await open_wizard(hass, "manual"), WITHOUT_KEY)
    assert result["step_id"] == "cloud"
    target = "custom_components.depow.config_flow.fetch_local_key"
    with patch(target, side_effect=CloudError("sign invalid")):
        result = await submit(hass, result, CLOUD)
    assert result["errors"] == {"base": "cloud_error"}
    with patch(target, return_value=ENTRY_DATA["local_key"]):
        result = await submit(hass, result, CLOUD)
    assert result["data"] == ENTRY_DATA  # the Tuya credentials are NOT saved
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_scan(hass: HomeAssistant, charger, found) -> None:
    found.append(DiscoveredDevice(ENTRY_DATA["device_id"], ENTRY_DATA["host"], "3.5", True))
    result = await open_wizard(hass, "scan")
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["step_id"] == "pick_device"
    result = await submit(hass, result, {"device_id": ENTRY_DATA["device_id"]})
    suggested = {str(key): (key.description or {}).get("suggested_value") for key in result["data_schema"].schema}
    assert suggested == {**WITHOUT_KEY, "local_key": None}


async def test_scan_finds_nothing(hass: HomeAssistant, found) -> None:
    result = await open_wizard(hass, "scan")
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["step_id"] == "nothing_found"


async def test_dhcp_updates_the_ip_address(hass: HomeAssistant, charger, running, found) -> None:
    charger.host = "192.0.2.77"
    found.append(DiscoveredDevice(ENTRY_DATA["device_id"], charger.host, "3.5", True))
    info = DhcpServiceInfo(ip=charger.host, hostname="", macaddress="d082eb000000")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=info)
    await hass.async_block_till_done()
    assert result["reason"] == "already_configured"
    assert running.data["host"] == "192.0.2.77"
    assert running.state is ConfigEntryState.LOADED


async def test_reconfigure(hass: HomeAssistant, charger, running) -> None:
    charger.host = "192.0.2.77"
    result = await running.start_reconfigure_flow(hass)
    result = await submit(hass, result, {"host": charger.host, "protocol_version": "3.5"})
    assert result["reason"] == "reconfigure_successful"
    assert running.data == {**ENTRY_DATA, "host": "192.0.2.77"}


# fast_retry comes before running: the thread reads the delay when it starts
async def test_new_local_key_while_running(hass: HomeAssistant, charger, fast_retry, monkeypatch, running) -> None:
    # The key is deemed wrong only after a few refusals in a row (see api.py)
    monkeypatch.setattr("custom_components.depow.api.AUTH_FAILURES_BEFORE_REAUTH", 3)
    charger.local_key = "a_new_key"
    flows = hass.config_entries.flow.async_progress
    await wait_for(hass, lambda: len(flows()) == 1)  # HA asks for the key by itself
    assert flows()[0]["step_id"] == "reauth_confirm"
    result = await submit(hass, flows()[0], {"local_key": "a_new_key"})
    assert result["reason"] == "reauth_successful"
    assert running.data["local_key"] == "a_new_key"
    assert running.state is ConfigEntryState.LOADED
