"""The coordinator: holds the charger's data and notifies the entities.

Step 6 polled the charger every 30 s. Now the charger PUSHES its changes:
the client's thread receives them and hands them to the coordinator,
which has no update interval anymore.
"""

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CannotConnect, DepowClient, DepowError, InvalidAuth
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# Declared here (not in __init__.py) so that every file can import it
# without a circular import.
type DepowConfigEntry = ConfigEntry[DepowCoordinator]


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
            # fresh, and the charger would refuse a second connection anyway.
            return self.data
        try:
            return await self.hass.async_add_executor_job(self.client.get_status)
        except CannotConnect as err:
            raise UpdateFailed(f"Charger not reachable: {err}") from err
        except InvalidAuth as err:
            raise ConfigEntryError(f"Wrong local key or protocol version: {err}") from err

    # --- Start / stop the client's thread ------------------------------------

    def start(self) -> None:
        self.client.start(on_dps=self._on_dps, on_error=self._on_error)
        self._listening = True

    async def async_stop(self) -> None:
        self._listening = False
        await self.hass.async_add_executor_job(self.client.stop)  # stop() blocks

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
