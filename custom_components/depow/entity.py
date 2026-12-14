"""Base class shared by all our entities."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_ID, DOMAIN
from .coordinator import DepowCoordinator


class DepowEntity(CoordinatorEntity[DepowCoordinator]):
    """An entity fed by the coordinator.

    CoordinatorEntity does the plumbing:
    - no polling of its own (should_poll = False);
    - listens to the coordinator, and rewrites its state after each read;
    - available = the coordinator's last read succeeded.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: DepowCoordinator, key: str) -> None:
        super().__init__(coordinator)
        device_id = coordinator.config_entry.data[CONF_DEVICE_ID]
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=coordinator.config_entry.title,
            manufacturer="Depow",
            model="EV Charger",
        )
