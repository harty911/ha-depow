"""Sensor platform: the charger's measurements, as HA sensor entities."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import parse_metrics
from .coordinator import DepowConfigEntry, DepowCoordinator
from .entity import DepowEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DepowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Called by HA for our entry, because __init__.py forwarded it to "sensor"."""
    coordinator = entry.runtime_data
    # No update_before_add: the coordinator already has data (first refresh)
    async_add_entities([DepowTemperatureSensor(coordinator), DepowPowerSensor(coordinator)])


class DepowTemperatureSensor(DepowEntity, SensorEntity):
    """Temperature inside the charger."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: DepowCoordinator) -> None:
        super().__init__(coordinator, "temperature")  # same unique_id as in step 5

    @property
    def native_value(self) -> float | None:
        """Read from the coordinator's shared data: no I/O here."""
        return parse_metrics(self.coordinator.data).get("temperature")


class DepowPowerSensor(DepowEntity, SensorEntity):
    """Charging power, all phases together."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: DepowCoordinator) -> None:
        super().__init__(coordinator, "power")

    @property
    def native_value(self) -> float | None:
        return parse_metrics(self.coordinator.data).get("power")
