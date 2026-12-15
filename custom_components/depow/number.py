"""Number platform: the charging current."""

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
)
from homeassistant.const import UnitOfElectricCurrent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DP_CHARGE_CURRENT
from .coordinator import DepowConfigEntry
from .entity import DepowEntity

CHARGE_CURRENT = NumberEntityDescription(
    key="charge_current",
    translation_key="charge_current",
    device_class=NumberDeviceClass.CURRENT,
    native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
    native_min_value=6,
    native_max_value=32,
    native_step=1,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DepowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([DepowChargeCurrentNumber(entry.runtime_data, CHARGE_CURRENT)])


class DepowChargeCurrentNumber(DepowEntity, NumberEntity):
    @property
    def native_value(self) -> int | None:
        return self.coordinator.data.get(DP_CHARGE_CURRENT)

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.send_setting({DP_CHARGE_CURRENT: int(value)})
