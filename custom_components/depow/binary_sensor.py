"""Binary sensor platform: on/off states of the charger."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import VEHICLE_CONNECTED_STATUSES, parse_status
from .coordinator import DepowConfigEntry
from .entity import DepowEntity


@dataclass(frozen=True, kw_only=True)
class DepowBinarySensorDescription(BinarySensorEntityDescription):
    is_on_fn: Callable[[dict[str, Any]], bool | None]  # raw DPs -> on/off/unknown


def _status_in(statuses: set[str]) -> Callable[[dict[str, Any]], bool | None]:
    """Build an is_on_fn: on when the status (DP 101) is one of `statuses`."""

    def is_on(dps: dict[str, Any]) -> bool | None:
        status = parse_status(dps)
        return None if status is None else status in statuses

    return is_on


BINARY_SENSORS = [
    DepowBinarySensorDescription(
        key="vehicle_connected",
        translation_key="vehicle_connected",  # default "Plug" name would be vague
        device_class=BinarySensorDeviceClass.PLUG,  # states shown as Plugged in / Unplugged
        is_on_fn=_status_in(VEHICLE_CONNECTED_STATUSES),
    ),
    DepowBinarySensorDescription(
        key="charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,  # default name: "Charging"
        is_on_fn=_status_in({"working"}),
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DepowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(DepowBinarySensor(coordinator, description) for description in BINARY_SENSORS)


class DepowBinarySensor(DepowEntity, BinarySensorEntity):
    entity_description: DepowBinarySensorDescription

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.is_on_fn(self.coordinator.data)
