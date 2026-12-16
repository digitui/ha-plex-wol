"""Update entity."""

from typing import Any

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PlexWolConfigEntry, PlexWolData, PowerStatus
from .entity import PlexWolEntity
from .plex_api import Release, release_for_platform

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlexWolConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the update entity."""
    async_add_entities([PlexUpdate(entry.runtime_data)])


class PlexUpdate(PlexWolEntity, UpdateEntity):
    """Plex Media Server updates, known even while the server is off."""

    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_title = "Plex Media Server"
    _attr_release_url = "https://www.plex.tv/media-server-downloads/"
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL
        | UpdateEntityFeature.PROGRESS
        | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(self, data: PlexWolData) -> None:
        """Initialise."""
        super().__init__(data.server, "plex_media_server")
        self._releases = data.releases

    async def async_added_to_hass(self) -> None:
        """Also follow the release feed."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._releases.async_add_listener(self._handle_coordinator_update)
        )

    @property
    def _release(self) -> Release | None:
        return release_for_platform(self._releases.data, self.coordinator.data.platform)

    @property
    def installed_version(self) -> str | None:
        """Return the version last seen running."""
        return self.coordinator.data.version

    @property
    def latest_version(self) -> str | None:
        """Return the newest version for the server's platform."""
        return self._release.version if self._release else None

    @property
    def in_progress(self) -> bool:
        """Return whether an update is being installed."""
        return self.coordinator.data.status is PowerStatus.UPDATING

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Compare Plex version numbers."""
        return self.coordinator.is_newer(latest_version, installed_version)

    async def async_release_notes(self) -> str | None:
        """Return the release notes as Markdown."""
        if not (release := self._release):
            return None
        return (
            "\n\n".join(
                f"### {title}\n\n"
                + "\n".join(f"- {line}" for line in text.splitlines() if line.strip())
                for title, text in (("New", release.added), ("Fixed", release.fixed))
                if text.strip()
            )
            or None
        )

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install the latest version."""
        await self.coordinator.async_install_update()
