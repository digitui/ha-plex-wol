"""Polling, power control and updating."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_BROADCAST_ADDRESS, CONF_HOST, CONF_MAC, CONF_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CHANNEL_PLEXPASS,
    CHANNEL_PUBLIC,
    CONF_CHANNEL,
    CONF_OFF_MODE,
    CONF_PROTECT_STREAMS,
    CONF_SSH_PORT,
    CONF_WAKE_TIMEOUT,
    CONF_WOL_PORT,
    DEFAULT_WAKE_TIMEOUT,
    DOMAIN,
    FAST_SCAN_INTERVAL,
    LOGGER,
    OFF_MODE_SHUTDOWN,
    RELEASE_SCAN_INTERVAL,
    SCAN_INTERVAL,
    SHUTDOWN_TIMEOUT,
    UPDATE_TIMEOUT,
)
from .helper import Helper, HelperConnectionError, HelperError
from .plex_api import (
    PlexAuthError,
    PlexError,
    PlexServer,
    Release,
    ServerInfo,
    Session,
    fetch_releases,
    version_key,
)
from .wol import send_magic_packet

type PlexWolConfigEntry = ConfigEntry[PlexWolData]


class PowerStatus(StrEnum):
    """Power state of the server."""

    OFF = "off"
    WAKING = "waking"
    ON = "on"
    PLEX_UNAVAILABLE = "plex_unavailable"
    SHUTTING_DOWN = "shutting_down"
    UPDATING = "updating"


@dataclass(frozen=True, slots=True)
class ServerState:
    """Latest known state. Version and platform survive a power-off."""

    status: PowerStatus
    version: str | None = None
    platform: str | None = None
    streams: int | None = None
    sessions: tuple[Session, ...] = ()


@dataclass(slots=True)
class PlexWolData:
    """Runtime data of a config entry."""

    server: ServerCoordinator
    releases: ReleaseCoordinator


def _store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, str | None]]:
    return Store(hass, 1, f"{DOMAIN}.{entry_id}")


async def async_remove_store(hass: HomeAssistant, entry_id: str) -> None:
    """Delete what was remembered about a server."""
    await _store(hass, entry_id).async_remove()


class ReleaseCoordinator(DataUpdateCoordinator[dict[str, Release]]):
    """Looks up the newest release on plex.tv."""

    config_entry: PlexWolConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PlexWolConfigEntry) -> None:
        """Initialise."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{entry.title} releases",
            update_interval=RELEASE_SCAN_INTERVAL,
        )

    async def _async_update_data(self) -> dict[str, Release]:
        plexpass = self.config_entry.options.get(CONF_CHANNEL) == CHANNEL_PLEXPASS
        try:
            return await fetch_releases(
                async_get_clientsession(self.hass),
                self.config_entry.data[CONF_TOKEN] if plexpass else None,
            )
        except PlexError as err:
            raise UpdateFailed(str(err)) from err


class ServerCoordinator(DataUpdateCoordinator[ServerState]):
    """Tracks the server. Being switched off is a normal state, not a failure."""

    config_entry: PlexWolConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: PlexWolConfigEntry,
        plex: PlexServer,
        helper: Helper | None,
    ) -> None:
        """Initialise."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=SCAN_INTERVAL,
        )
        self.plex = plex
        self.helper = helper
        self._saved = _store(hass, entry.entry_id)
        self._version: str | None = None
        self._platform: str | None = None
        self._transition: PowerStatus | None = None
        self._deadline = 0.0
        # After a shutdown request Plex keeps answering for a few seconds. A
        # wake request in that window must not mistake those answers for "up".
        self._still_going_down = False
        self._update_lock = asyncio.Lock()

    async def _async_setup(self) -> None:
        if saved := await self._saved.async_load():
            self._version = saved.get("version")
            self._platform = saved.get("platform")

    # --- polling ---------------------------------------------------------

    async def _async_update_data(self) -> ServerState:
        streams: int | None = None
        sessions: tuple[Session, ...] = ()
        try:
            info = await self.plex.info()
            sessions = tuple(await self.plex.sessions())
            streams = len(sessions)
        except PlexAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PlexError as err:
            LOGGER.debug("Plex not answering: %s", err)
            observed = (
                PowerStatus.PLEX_UNAVAILABLE
                if await self._host_is_up()
                else PowerStatus.OFF
            )
        else:
            observed = PowerStatus.ON
            await self._remember(info)

        status = self._resolve(observed)
        if status is PowerStatus.WAKING and observed is PowerStatus.OFF:
            try:
                await self._send_magic_packet()
            except HomeAssistantError as err:
                LOGGER.warning("%s", err)
        self.update_interval = FAST_SCAN_INTERVAL if self._transition else SCAN_INTERVAL
        return ServerState(status, self._version, self._platform, streams, sessions)

    def _resolve(self, observed: PowerStatus) -> PowerStatus:
        """Combine what was observed with what is being waited for."""
        if observed is PowerStatus.OFF:
            self._still_going_down = False
        match self._transition:
            case None:
                return observed
            case PowerStatus.UPDATING:
                return PowerStatus.UPDATING
            case PowerStatus.WAKING:
                done = observed is PowerStatus.ON and not self._still_going_down
            case _:
                done = observed is PowerStatus.OFF
        if done:
            self._transition = None
            return observed
        if monotonic() > self._deadline:
            LOGGER.warning(
                "%s: gave up on '%s', the server is still '%s'",
                self.name,
                self._transition,
                observed,
            )
            self._transition = None
            self._still_going_down = False
            return observed
        return self._transition

    async def _host_is_up(self) -> bool:
        """Tell a stopped Plex from a stopped machine, using the SSH port."""
        data = self.config_entry.data
        try:
            async with asyncio.timeout(4):
                _, writer = await asyncio.open_connection(
                    data[CONF_HOST], data[CONF_SSH_PORT]
                )
        except ConnectionRefusedError:
            return True  # Something had to be running to refuse us.
        except OSError, TimeoutError:
            return False
        writer.close()
        return True

    async def _remember(self, info: ServerInfo) -> None:
        if (info.version, info.platform) != (self._version, self._platform):
            self._version, self._platform = info.version, info.platform
            await self._saved.async_save(
                {"version": info.version, "platform": info.platform}
            )

    # --- power -----------------------------------------------------------

    def _begin(self, transition: PowerStatus, timeout: float) -> None:
        self._transition = transition
        self._deadline = monotonic() + timeout

    async def _send_magic_packet(self) -> None:
        data = self.config_entry.data
        try:
            await self.hass.async_add_executor_job(
                send_magic_packet,
                data[CONF_MAC],
                data[CONF_BROADCAST_ADDRESS],
                data[CONF_WOL_PORT],
            )
        except OSError as err:
            raise HomeAssistantError(f"Could not send magic packet: {err}") from err

    async def async_wake(self) -> None:
        """Wake the server. Packets are repeated on each poll until it is up."""
        if self._transition is PowerStatus.UPDATING:
            return
        await self._send_magic_packet()
        self._begin(
            PowerStatus.WAKING,
            self.config_entry.options.get(CONF_WAKE_TIMEOUT, DEFAULT_WAKE_TIMEOUT),
        )
        await self.async_refresh()

    async def async_shut_down(self) -> None:
        """Put the server in to its Wake-on-LAN state."""
        if self._transition is PowerStatus.UPDATING:
            raise HomeAssistantError("Plex is being updated; not shutting down")
        helper = self._require_helper()
        await self._ensure_idle("shut down")
        mode = self.config_entry.options.get(CONF_OFF_MODE, OFF_MODE_SHUTDOWN)
        try:
            await helper.run(mode)
        except HelperConnectionError as err:
            await self.async_refresh()
            if self.data.status is PowerStatus.OFF:
                return
            raise HomeAssistantError(str(err)) from err
        except HelperError as err:
            raise HomeAssistantError(f"Shutdown refused: {err}") from err
        self._still_going_down = True
        self._begin(PowerStatus.SHUTTING_DOWN, SHUTDOWN_TIMEOUT)
        await self.async_refresh()

    def _require_helper(self) -> Helper:
        if self.helper is None:
            raise HomeAssistantError(
                "This needs the server helper, which is not set up. "
                "Reconfigure the integration to add it"
            )
        return self.helper

    async def _ensure_idle(self, action: str) -> None:
        """Refuse to interrupt someone who is watching."""
        if not self.config_entry.options.get(CONF_PROTECT_STREAMS, True):
            return
        try:
            streams = len(await self.plex.sessions())
        except PlexError:
            return  # Plex is not running, so nothing is playing.
        if streams:
            raise HomeAssistantError(
                f"Will not {action} while {streams} stream(s) are playing"
            )

    # --- updating --------------------------------------------------------

    async def _wait_until(
        self, ready: Callable[[ServerState], bool], timeout: float, what: str
    ) -> None:
        deadline = monotonic() + timeout
        while True:
            await self.async_refresh()
            if self.last_update_success and ready(self.data):
                return
            if monotonic() > deadline:
                raise HomeAssistantError(f"Timed out waiting for {what}")
            await asyncio.sleep(FAST_SCAN_INTERVAL.total_seconds())

    async def async_install_update(self) -> None:
        """Update Plex, waking the server first and putting it back after."""
        if self._update_lock.locked():
            raise HomeAssistantError("An update is already running")
        async with self._update_lock:
            if self._transition is PowerStatus.SHUTTING_DOWN:
                raise HomeAssistantError("The server is shutting down")
            was_off = self.data.status is PowerStatus.OFF
            if was_off:
                await self.async_wake()
            if self.data.status is not PowerStatus.ON:
                await self._wait_until(
                    lambda state: state.status is PowerStatus.ON,
                    self.config_entry.options.get(
                        CONF_WAKE_TIMEOUT, DEFAULT_WAKE_TIMEOUT
                    ),
                    "Plex to come up",
                )
            await self._ensure_idle("update")

            self._begin(PowerStatus.UPDATING, UPDATE_TIMEOUT)
            self.async_set_updated_data(
                ServerState(PowerStatus.UPDATING, self._version, self._platform, 0)
            )
            try:
                await self._install()
            except (PlexError, HelperError) as err:
                raise HomeAssistantError(f"Plex update failed: {err}") from err
            finally:
                self._transition = None
                await self.async_refresh()

            if was_off and self.helper:
                try:
                    await self.async_shut_down()
                except HomeAssistantError as err:
                    LOGGER.warning("Updated, but left the server on: %s", err)

    async def _install(self) -> None:
        before = self._version
        if (await self.plex.updater_status()).can_install:
            await self._install_with_plex()
            changed = True
        else:
            changed = await self._install_with_helper()

        async def _answers() -> bool:
            try:
                await self._remember(await self.plex.info())
            except PlexError:
                return False
            return not changed or self._version != before

        await self._poll(_answers, "Plex to come back on the new version")

    async def _install_with_plex(self) -> None:
        """Use the updater built in to Plex for Windows and macOS."""
        await self.plex.updater_download()

        async def _downloaded() -> bool:
            status = await self.plex.updater_status()
            if status.state in ("error", "notify", "skipped"):
                raise PlexError(f"Plex updater reports '{status.state}'")
            return status.state == "downloaded"

        await self._poll(_downloaded, "Plex to download the update")
        await self.plex.updater_apply()

    async def _install_with_helper(self) -> bool:
        """Have the server install the package. Returns False if already current."""
        channel = self.config_entry.options.get(CONF_CHANNEL, CHANNEL_PUBLIC)
        helper = self._require_helper()
        await helper.run(f"update {channel}")
        result: dict[str, object] = {}

        async def _finished() -> bool:
            nonlocal result
            try:
                result = await helper.run("update-status")
            except HelperConnectionError as err:
                LOGGER.debug("Update status not available: %s", err)
                return False
            if result["state"] == "failed":
                raise HelperError(str(result.get("message")))
            return result["state"] == "done"

        await self._poll(_finished, "the server to install the update")
        return bool(result.get("changed"))

    async def _poll(self, check: Callable, what: str) -> None:
        while not await check():
            if monotonic() > self._deadline:
                raise HomeAssistantError(f"Timed out waiting for {what}")
            await asyncio.sleep(FAST_SCAN_INTERVAL.total_seconds())

    def is_newer(self, latest: str, installed: str) -> bool:
        """Compare Plex versions, ignoring the commit hash."""
        return version_key(latest) > version_key(installed)
