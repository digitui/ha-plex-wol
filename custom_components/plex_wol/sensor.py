"""Sensors."""

from collections.abc import Callable
from dataclasses import dataclass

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

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PlexWolSensorDescription(SensorEntityDescription):
    """Describes a sensor."""

    value: Callable[[ServerState], StateType]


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
