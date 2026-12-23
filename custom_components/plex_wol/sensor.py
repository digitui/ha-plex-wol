"""Sensors."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .coordinator import (
    PlexWolConfigEntry,
    PowerStatus,
    ServerCoordinator,
    ServerState,
)
from .entity import PlexWolEntity
from .views import image_url

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PlexWolSensorDescription(SensorEntityDescription):
    """Describes a sensor."""

    value: Callable[[ServerState], StateType]
    attributes: Callable[[ServerState, str], dict[str, Any]] | None = None


SENSORS = (
    PlexWolSensorDescription(
        key="status",
        device_class=SensorDeviceClass.ENUM,
        options=[status.value for status in PowerStatus],
        value=lambda state: state.status.value,
    ),
    PlexWolSensorDescription(
        key="version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda state: state.version,
    ),
    PlexWolSensorDescription(
        key="streams",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda state: state.streams,
        attributes=lambda state, entry_id: {
            "sessions": [
                {
                    "title": session.title,
                    "detail": session.detail,
                    "media_type": session.media_type,
                    "device": session.device,
                    "user": session.user,
                    "state": session.state,
                    "progress": session.progress,
                    "image": image_url(entry_id, session),
                }
                for session in state.sessions
            ]
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlexWolConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(
        PlexWolSensor(entry.runtime_data.server, description) for description in SENSORS
    )


class PlexWolSensor(PlexWolEntity, SensorEntity):
    """A value from the server state."""

    entity_description: PlexWolSensorDescription
    # Changes every poll while something plays; not worth keeping in history.
    _unrecorded_attributes = frozenset({"sessions"})

    def __init__(
        self, coordinator: ServerCoordinator, description: PlexWolSensorDescription
    ) -> None:
        """Initialise."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Return the value."""
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return what is playing, for the streams sensor."""
        if self.entity_description.attributes is None:
            return None
        return self.entity_description.attributes(
            self.coordinator.data, self.coordinator.config_entry.entry_id
        )
