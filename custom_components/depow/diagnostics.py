"""Diagnostics: the JSON file of the entry's "Download diagnostics" button.

People attach this file to public bug reports: no secret may get in.
"""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_DEVICE_ID, CONF_LOCAL_KEY
from .coordinator import DepowConfigEntry

# The values of these keys are replaced by "**REDACTED**"
TO_REDACT = {CONF_DEVICE_ID, CONF_LOCAL_KEY}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: DepowConfigEntry) -> dict[str, Any]:
    """HA finds this function by its name, and adds its own version, ours, etc."""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "version": entry.version,
            "data": async_redact_data(entry.data, TO_REDACT),
            "options": dict(entry.options),
        },
        "connected": coordinator.last_update_success,
        "last_error": repr(coordinator.last_exception) if coordinator.last_exception else None,
        "dps": coordinator.data,  # raw: tells us what the charger really sends
    }
