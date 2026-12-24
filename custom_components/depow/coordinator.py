"""The coordinator: holds the charger's data and notifies the entities.

No polling: the charger PUSHES its changes.
The client's thread receives them and hands them to the coordinator.
"""

import json
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.hass_dict import HassKey

from .api import (
    AUTH_FAILURES_BEFORE_REAUTH,
    DP_CHARGE_MODE,
    CannotConnect,
    DepowClient,
    DepowError,
    InvalidAuth,
    parse_charge_mode,
)
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# Declared here (not in __init__.py) so that every file can import it
# without a circular import.
type DepowConfigEntry = ConfigEntry[DepowCoordinator]

# Key refusals at startup, per entry. Kept in hass.data, not in the coordinator:
# each setup retry of HA builds a new coordinator.
STARTUP_AUTH_FAILURES: HassKey[dict[str, int]] = HassKey(f"{DOMAIN}_startup_auth_failures")


class DepowCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """`self.data` is the latest value of every DP, raw."""

    def __init__(self, hass: HomeAssistant, entry: DepowConfigEntry, client: DepowClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,  # only used in log messages
            update_interval=None,  # no polling: the data is pushed
        )
        self.client = client
        self._listening = False

    async def _async_update_data(self) -> dict[str, Any]:
        """Only used for the first refresh, before the thread starts."""
        if self._listening:
            # e.g. the "Update entity" action: the thread already keeps the data
            # fresh, no need for a second connection.
            return self.data
        failures = self.hass.data.setdefault(STARTUP_AUTH_FAILURES, {})
        entry_id = self.config_entry.entry_id
        try:
            dps = await self.hass.async_add_executor_job(self.client.get_status)
        except CannotConnect as err:
            raise UpdateFailed(f"Charger not reachable: {err}") from err
        except InvalidAuth as err:
            # Often a glitch, not a wrong key (see api.py): let HA retry the setup
            failures[entry_id] = failures.get(entry_id, 0) + 1
            if failures[entry_id] < AUTH_FAILURES_BEFORE_REAUTH:
                raise UpdateFailed(f"Key or version refused ({failures[entry_id]} in a row): {err}") from err
            # HA starts the "reauth" step of our config flow
            raise ConfigEntryAuthFailed(f"Wrong local key or protocol version: {err}") from err
        failures.pop(entry_id, None)
        return dps

    # --- Start / stop the client's thread ------------------------------------

    def start(self) -> None:
        self.client.start(on_dps=self._on_dps, on_error=self._on_error)
        self._listening = True

    async def async_stop(self) -> None:
        self._listening = False
        await self.hass.async_add_executor_job(self.client.stop)  # stop() blocks

    # --- Write to the charger (called by the entities) -------------------------

    @callback
    def send_command(self, dps: dict[str, Any]) -> None:
        """Send DPs that the charger never reports back (start/stop)."""
        if not self.last_update_success:
            # The user sees this message, translated ("exceptions" in translations/*.json)
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_connected")
        self.client.send(dps)

    @callback
    def send_setting(self, dps: dict[str, Any]) -> None:
        """Send DPs, and show the new values without waiting for the charger.

        This is an "optimistic" update: if the charger refuses a value, the
        full status that the client asks for after each write corrects it.
        """
        self.send_command(dps)
        self._handle_dps(dps)

    @callback
    def change_charge_mode(self, **changes: Any) -> None:
        """DP 151 is one JSON document: change some fields, send it whole."""
        mode = parse_charge_mode(self.data)
        if not mode:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="charge_mode_unknown")
        self.send_setting({DP_CHARGE_MODE: json.dumps({**mode, **changes}, separators=(",", ":"))})

    # --- Called FROM THE CLIENT'S THREAD: never touch HA from here -----------
    # call_soon_threadsafe() asks the event loop to run the function itself.

    def _on_dps(self, dps: dict[str, Any]) -> None:
        self.hass.loop.call_soon_threadsafe(self._handle_dps, dps)

    def _on_error(self, err: DepowError) -> None:
        self.hass.loop.call_soon_threadsafe(self._handle_error, err)

    # --- Run in the event loop ------------------------------------------------
    # @callback: a plain (non async) function that is safe to run in the loop.

    @callback
    def _handle_dps(self, dps: dict[str, Any]) -> None:
        # A push only holds the DPs that changed: merge them into what we have
        self.async_set_updated_data({**(self.data or {}), **dps})

    @callback
    def _handle_error(self, err: DepowError) -> None:
        # Entities become unavailable; HA logs the error once, and "recovered" later
        self.async_set_update_error(err)
        if isinstance(err, InvalidAuth):
            # Refused many times in a row (see api.py): ask the user for the new key
            self.config_entry.async_start_reauth(self.hass)
