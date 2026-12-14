"""Sensor platform: the charger's measurements, as HA sensor entities."""

from datetime import timedelta

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DepowConfigEntry
from .api import DepowClient, DepowError, parse_temperature
from .const import CONF_DEVICE_ID, DOMAIN

# How often HA calls async_update() on our entities (default: 30 s)
SCAN_INTERVAL = timedelta(seconds=30)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DepowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Called by HA for our entry, because __init__.py forwarded it to "sensor"."""
    # update_before_add: read a first value before the entity shows up
    async_add_entities([DepowTemperatureSensor(entry)], update_before_add=True)


class DepowTemperatureSensor(SensorEntity):
    """Temperature inside the charger."""

    # What kind of value it is: HA picks the icon, the unit conversion,
    # the default name ("Temperature", translated) and the history graph.
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    # MEASUREMENT = an instant value: HA keeps long-term statistics (min/mean/max)
    _attr_state_class = SensorStateClass.MEASUREMENT
    # Name = device name + entity name -> "Depow charger Temperature"
    _attr_has_entity_name = True

    def __init__(self, entry: DepowConfigEntry) -> None:
        self._client: DepowClient = entry.runtime_data
        device_id = entry.data[CONF_DEVICE_ID]

        # Stable ID: lets the user rename the entity, change its icon, etc.
        # and keeps its history. Must never change, unique within the domain.
        self._attr_unique_id = f"{device_id}_temperature"

        # Attaches the entity to a device in the device registry.
        # Every entity with the same identifiers lands on the same device.
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=entry.title,
            manufacturer="Depow",
            model="EV Charger",
        )

    async def async_update(self) -> None:
        """Polling: HA calls this every SCAN_INTERVAL."""
        try:
            dps = await self.hass.async_add_executor_job(self._client.get_status)
        except DepowError:
            # The entity shows "unavailable" instead of an outdated value
            self._attr_available = False
            return
        self._attr_available = True
        self._attr_native_value = parse_temperature(dps)
