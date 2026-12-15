"""Switch platform: start/stop the charge, and follow the schedule or not."""

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DP_DO_CHARGE, MODE_IMMEDIATE, MODE_SCHEDULED, parse_charge_mode, parse_status
from .coordinator import DepowConfigEntry
from .entity import DepowEntity

CHARGING = SwitchEntityDescription(key="charging", translation_key="charging")
SCHEDULED = SwitchEntityDescription(key="scheduled", translation_key="scheduled")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DepowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            DepowChargingSwitch(coordinator, CHARGING),
            DepowScheduledSwitch(coordinator, SCHEDULED),
        ]
    )


class DepowChargingSwitch(DepowEntity, SwitchEntity):
    @property
    def is_on(self) -> bool | None:
        """The real state (DP 109), not the last command we sent."""
        status = parse_status(self.coordinator.data)
        return None if status is None else status == "working"

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.send_command({DP_DO_CHARGE: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.send_command({DP_DO_CHARGE: False})


class DepowScheduledSwitch(DepowEntity, SwitchEntity):
    """On: charge within the scheduled window (time.py). Off: charge at once."""

    @property
    def is_on(self) -> bool | None:
        mode = parse_charge_mode(self.coordinator.data).get("m")
        return None if mode is None else mode == MODE_SCHEDULED

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.change_charge_mode(m=MODE_SCHEDULED)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.change_charge_mode(m=MODE_IMMEDIATE)
