"""Time platform: start and end of the scheduled window."""

from datetime import time

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import parse_charge_mode
from .coordinator import DepowConfigEntry
from .entity import DepowEntity

# `key` is also the name of the field in DP 151.
# CONFIG: a setting, shown in its own section of the device page.
TIMES = [
    TimeEntityDescription(key="ss", translation_key="schedule_start", entity_category=EntityCategory.CONFIG),
    TimeEntityDescription(key="se", translation_key="schedule_end", entity_category=EntityCategory.CONFIG),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DepowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(DepowScheduleTime(entry.runtime_data, description) for description in TIMES)


class DepowScheduleTime(DepowEntity, TimeEntity):
    @property
    def native_value(self) -> time | None:
        try:
            return time.fromisoformat(parse_charge_mode(self.coordinator.data)[self.entity_description.key])
        except (KeyError, TypeError, ValueError):
            return None

    async def async_set_value(self, value: time) -> None:
        self.coordinator.change_charge_mode(**{self.entity_description.key: value.strftime("%H:%M")})
