"""Base class shared by all our entities."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_ID, DOMAIN
from .coordinator import DepowCoordinator


class DepowEntity(CoordinatorEntity[DepowCoordinator]):
    """An entity fed by the coordinator, described by an EntityDescription.

    CoordinatorEntity does the plumbing:
    - no polling of its own (should_poll = False);
    - listens to the coordinator, and rewrites its state after each update;
    - available = the coordinator's last update succeeded.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: DepowCoordinator, description: EntityDescription) -> None:
        super().__init__(coordinator)
        # HA reads key, device_class, unit, translation_key... from here
        self.entity_description = description
        device_id = coordinator.config_entry.data[CONF_DEVICE_ID]
        self._attr_unique_id = f"{device_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=coordinator.config_entry.title,
            manufacturer="Depow",
            model="EV Charger",
        )
