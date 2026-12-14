"""Depow integration: start and stop a config entry."""

import logging

from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant

from .api import DepowClient
from .const import CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_PROTOCOL_VERSION
from .coordinator import DepowConfigEntry, DepowCoordinator

_LOGGER = logging.getLogger(__name__)

# The entity types we provide: one file per platform (sensor.py, ...)
PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: DepowConfigEntry) -> bool:
    """Start ONE entry (one charger).

    HA calls it at every startup, for each stored entry, and right after
    the config flow creates a new entry.
    `entry.data` holds what the form saved.
    """
    client = DepowClient(
        entry.data[CONF_HOST],
        entry.data[CONF_DEVICE_ID],
        entry.data[CONF_LOCAL_KEY],
        entry.data[CONF_PROTOCOL_VERSION],
    )
    coordinator = DepowCoordinator(hass, entry, client)

    # First read, before creating the entities. Replaces our try/except of step 4:
    # UpdateFailed -> ConfigEntryNotReady (retry), ConfigEntryError -> SETUP_ERROR.
    await coordinator.async_config_entry_first_refresh()
    _LOGGER.debug("First status of '%s': %s", entry.title, coordinator.data)

    # Keep the coordinator for the platforms and for unload
    entry.runtime_data = coordinator

    # Hand the entry to each platform: HA calls async_setup_entry() in sensor.py
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _LOGGER.info("Entry '%s' set up: device %s at %s", entry.title, entry.data[CONF_DEVICE_ID], entry.data[CONF_HOST])
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DepowConfigEntry) -> bool:
    """Stop ONE entry: must undo everything async_setup_entry did.

    HA calls it when the entry is reloaded, disabled or deleted.
    Without this function, HA cannot reload the entry without a restart.
    The coordinator's timer stops by itself when the entry unloads.
    """
    # First remove the entities...
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    # ...then close the connection they were using
    await hass.async_add_executor_job(entry.runtime_data.client.close)
    _LOGGER.info("Entry '%s' unloaded", entry.title)
    return True
