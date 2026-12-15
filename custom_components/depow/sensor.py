"""Sensor platform: the charger's measurements, as HA sensor entities."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import STATUSES, parse_metrics, parse_status
from .coordinator import DepowConfigEntry
from .entity import DepowEntity


@dataclass(frozen=True, kw_only=True)
class DepowSensorDescription(SensorEntityDescription):
    """What HA needs to know about a sensor, plus how to read its value."""

    value_fn: Callable[[dict[str, Any]], Any]  # raw DPs -> value


# One line per sensor: no class to write for each one.
# `key` makes the unique_id: never change it (temperature and power keep step 5-6 ids).
SENSORS = [
    DepowSensorDescription(
        key="status",
        translation_key="status",  # name and states in translations/*.json, icons in icons.json
        device_class=SensorDeviceClass.ENUM,
        options=STATUSES,
        value_fn=parse_status,
    ),
    DepowSensorDescription(
        key="power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda dps: parse_metrics(dps).get("power"),
    ),
    DepowSensorDescription(
        key="energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        # Only grows (never reset): usable in the Energy dashboard
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda dps: parse_metrics(dps).get("energy"),
    ),
    DepowSensorDescription(
        key="voltage_l1",
        translation_key="voltage_l1",  # the default name "Voltage" is not precise enough
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda dps: parse_metrics(dps).get("voltage_l1"),
    ),
    DepowSensorDescription(
        key="current_l1",
        translation_key="current_l1",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda dps: parse_metrics(dps).get("current_l1"),
    ),
    DepowSensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda dps: parse_metrics(dps).get("temperature"),
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DepowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Called by HA for our entry, because __init__.py forwarded it to "sensor"."""
    coordinator = entry.runtime_data
    async_add_entities(DepowSensor(coordinator, description) for description in SENSORS)


class DepowSensor(DepowEntity, SensorEntity):
    """Any of our sensors: everything specific is in its description."""

    entity_description: DepowSensorDescription  # tells the type checker about value_fn

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)
