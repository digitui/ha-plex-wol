"""Base entity."""

from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SSL
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ServerCoordinator


class PlexWolEntity(CoordinatorEntity[ServerCoordinator]):
    """An entity of the Plex server device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ServerCoordinator, key: str) -> None:
        """Initialise."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        scheme = "https" if entry.data[CONF_SSL] else "http"
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            name=entry.title,
            manufacturer="Plex",
            model="Plex Media Server",
            configuration_url=(
                f"{scheme}://{entry.data[CONF_HOST]}:{entry.data[CONF_PORT]}/web"
            ),
        )
