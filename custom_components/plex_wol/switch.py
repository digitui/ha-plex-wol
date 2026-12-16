"""Power switch."""

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PlexWolConfigEntry, PowerStatus
from .entity import PlexWolEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlexWolConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switch."""
    async_add_entities([PowerSwitch(entry.runtime_data.server, "power")])


class PowerSwitch(PlexWolEntity, SwitchEntity):
    """On wakes the server, off shuts it down ready for Wake-on-LAN."""

    _attr_device_class = SwitchDeviceClass.SWITCH

    @property
    def is_on(self) -> bool:
        """Return the state the server is in, or is heading to."""
        return self.coordinator.data.status not in (
            PowerStatus.OFF,
            PowerStatus.SHUTTING_DOWN,
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Wake the server."""
        await self.coordinator.async_wake()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Shut the server down."""
        await self.coordinator.async_shut_down()
