"""Plex Wake-on-LAN: keep a Plex server switched off until it is needed."""

from __future__ import annotations

from homeassistant.const import (
    CONF_HOST,
    CONF_PORT,
    CONF_SSL,
    CONF_TOKEN,
    CONF_VERIFY_SSL,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_SSH_HOST_KEY,
    CONF_SSH_PORT,
    CONF_SSH_PRIVATE_KEY,
    CONF_SSH_USERNAME,
    PLATFORMS,
)
from .coordinator import (
    PlexWolConfigEntry,
    PlexWolData,
    ReleaseCoordinator,
    ServerCoordinator,
    async_remove_store,
)
from .helper import Helper
from .plex_api import PlexServer


async def async_setup_entry(hass: HomeAssistant, entry: PlexWolConfigEntry) -> bool:
    """Set up a server. Succeeds whether or not the server is switched on."""
    data = entry.data
    server = ServerCoordinator(
        hass,
        entry,
        PlexServer(
            async_get_clientsession(hass, verify_ssl=data[CONF_VERIFY_SSL]),
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_SSL],
            data[CONF_TOKEN],
        ),
        Helper(
            data[CONF_HOST],
            data[CONF_SSH_PORT],
            data[CONF_SSH_USERNAME],
            data[CONF_SSH_PRIVATE_KEY],
            data[CONF_SSH_HOST_KEY],
        )
        if data.get(CONF_SSH_HOST_KEY)
        else None,
    )
    releases = ReleaseCoordinator(hass, entry)
    await server.async_config_entry_first_refresh()
    await releases.async_refresh()  # plex.tv being down must not block setup.

    entry.runtime_data = PlexWolData(server, releases)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PlexWolConfigEntry) -> bool:
    """Unload a server."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: PlexWolConfigEntry) -> None:
    """Clean up after a removed server."""
    await async_remove_store(hass, entry.entry_id)
