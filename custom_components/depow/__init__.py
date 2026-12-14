"""Depow integration: start and stop a config entry."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady

from .api import CannotConnect, DepowClient, InvalidAuth
from .const import CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_PROTOCOL_VERSION

_LOGGER = logging.getLogger(__name__)

# The entity types we provide: one file per platform (sensor.py, ...)
PLATFORMS = [Platform.SENSOR]

# Typed entry: entry.runtime_data is a DepowClient (helps the editor and type checkers)
type DepowConfigEntry = ConfigEntry[DepowClient]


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
    try:
        status = await hass.async_add_executor_job(client.get_status)
    except CannotConnect as err:
        # Temporary problem: HA will retry later by itself (state SETUP_RETRY)
        raise ConfigEntryNotReady(f"Charger {entry.data[CONF_HOST]} not reachable: {err}") from err
    except InvalidAuth as err:
        # Permanent problem: no retry (state SETUP_ERROR). Step 10 will offer a fix.
        raise ConfigEntryError(f"Wrong local key or protocol version: {err}") from err

    _LOGGER.debug("First status of '%s': %s", entry.title, status)

    # Keep the client for the platforms (next steps) and for unload
    entry.runtime_data = client

    # Hand the entry to each platform: HA calls async_setup_entry() in sensor.py
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _LOGGER.info("Entry '%s' set up: device %s at %s", entry.title, entry.data[CONF_DEVICE_ID], entry.data[CONF_HOST])
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DepowConfigEntry) -> bool:
    """Stop ONE entry: must undo everything async_setup_entry did.

    HA calls it when the entry is reloaded, disabled or deleted.
    Without this function, HA cannot reload the entry without a restart.
    """
    # First remove the entities...
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    # ...then close the connection they were using
    await hass.async_add_executor_job(entry.runtime_data.close)
    _LOGGER.info("Entry '%s' unloaded", entry.title)
    return True
