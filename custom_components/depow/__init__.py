"""Depow integration: load the card once, then start and stop each config entry."""

import logging

from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import DepowClient
from .const import CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_LOG_EXCHANGES, CONF_PROTOCOL_VERSION, DOMAIN
from .coordinator import DepowConfigEntry, DepowCoordinator
from .frontend import async_register_card

_LOGGER = logging.getLogger(__name__)

# The entity types we provide: one file per platform (sensor.py, ...)
PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

# Nothing to write in configuration.yaml
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Called ONCE, before the entries: for what all the chargers share."""
    await async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DepowConfigEntry) -> bool:
    """Start ONE entry (one charger).

    HA calls it at every startup, for each stored entry, and right after
    the config flow creates a new entry.
    `entry.data` holds what the form saved.
    """
    # One logger per entry, so that the option of one charger does not affect another.
    # NOTSET: no level of its own, it follows the level of the integration.
    exchange_logger = logging.getLogger(f"{__name__}.exchanges.{entry.entry_id}")
    exchange_logger.setLevel(logging.DEBUG if entry.options.get(CONF_LOG_EXCHANGES) else logging.NOTSET)

    client = DepowClient(
        entry.data[CONF_HOST],
        entry.data[CONF_DEVICE_ID],
        entry.data[CONF_LOCAL_KEY],
        entry.data[CONF_PROTOCOL_VERSION],
        exchange_logger,
    )
    coordinator = DepowCoordinator(hass, entry, client)

    # First read, before creating the entities. Errors decide what HA does next:
    # UpdateFailed -> ConfigEntryNotReady (retry), ConfigEntryAuthFailed -> reauth
    # (only after many key refusals in a row: see the coordinator).
    await coordinator.async_config_entry_first_refresh()
    _LOGGER.debug("First status of '%s': %s", entry.title, coordinator.data)

    # Keep the coordinator for the platforms
    entry.runtime_data = coordinator

    # Now keep a connection open, to receive what the charger pushes.
    # async_on_unload: HA calls async_stop when the entry unloads, and also
    # if something below fails, so the thread can never be left running.
    coordinator.start()
    entry.async_on_unload(coordinator.async_stop)

    # Hand the entry to each platform: HA calls async_setup_entry() in sensor.py
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _LOGGER.info("Entry '%s' set up: device %s at %s", entry.title, entry.data[CONF_DEVICE_ID], entry.data[CONF_HOST])
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DepowConfigEntry) -> bool:
    """Stop ONE entry: must undo everything async_setup_entry did.

    HA calls it when the entry is reloaded, disabled or deleted.
    Without this function, HA cannot reload the entry without a restart.
    The client's thread is stopped afterwards, by the async_on_unload callback.
    """
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    _LOGGER.info("Entry '%s' unloaded", entry.title)
    return unloaded
