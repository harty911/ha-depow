"""The coordinator: ONE read of the charger, shared by all the entities."""

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CannotConnect, DepowClient, InvalidAuth
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(seconds=30)

# Declared here (not in __init__.py) so that every file can import it
# without a circular import.
type DepowConfigEntry = ConfigEntry[DepowCoordinator]


class DepowCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the charger every UPDATE_INTERVAL.

    The [dict[str, Any]] is the type of `self.data`: here, the raw DPs.
    """

    def __init__(self, hass: HomeAssistant, entry: DepowConfigEntry, client: DepowClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,  # only used in log messages
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, Any]:
        """The only place where we read the charger. Its result becomes self.data."""
        try:
            return await self.hass.async_add_executor_job(self.client.get_status)
        except CannotConnect as err:
            # Entities become unavailable; we retry at the next interval.
            # During the first refresh, it becomes ConfigEntryNotReady.
            raise UpdateFailed(f"Charger not reachable: {err}") from err
        except InvalidAuth as err:
            # During the first refresh: SETUP_ERROR, the entry does not start.
            # Later: logged as an error, entities unavailable (step 10: reauth).
            raise ConfigEntryError(f"Wrong local key or protocol version: {err}") from err
