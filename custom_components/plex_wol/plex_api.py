"""Minimal async clients for Plex Media Server and the plex.tv download feed."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import re
from typing import Any

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout

DOWNLOADS_URL = "https://plex.tv/api/downloads/5.json"
MAX_IMAGE = 2 * 1024 * 1024


class PlexError(Exception):
    """Plex could not be reached or gave an unusable answer."""


class PlexAuthError(PlexError):
    """Plex rejected the token."""


@dataclass(frozen=True, slots=True)
class ServerInfo:
    """What the server says about itself."""

    machine_id: str
    name: str
    version: str
    platform: str


@dataclass(frozen=True, slots=True)
class Session:
    """Something being played."""

    title: str
    detail: str | None
    media_type: str
    device: str
    user: str | None
    state: str
    progress: int | None
    key: str | None = None
    art: str | None = None  # Plex path of the poster or cover; needs the token


@dataclass(frozen=True, slots=True)
class UpdaterStatus:
    """State of the updater built in to Plex (Windows and macOS)."""

    can_install: bool
    version: str | None
    state: str | None


@dataclass(frozen=True, slots=True)
class Release:
    """A published Plex Media Server release."""

    version: str
    released: datetime | None
    added: str
    fixed: str


def version_key(version: str) -> tuple[int, ...]:
    """Turn '1.43.2.10687-563d026ea' into (1, 43, 2, 10687) for comparison."""
    return tuple(int(part) for part in re.findall(r"\d+", version.split("-")[0]))


class PlexServer:
    """Talks to one Plex Media Server."""

    def __init__(
        self, session: ClientSession, host: str, port: int, ssl: bool, token: str
    ) -> None:
        """Initialise. Certificate checking is decided by the session."""
        self._session = session
        self._base = f"{'https' if ssl else 'http'}://{host}:{port}"
        self._headers = {"Accept": "application/json", "X-Plex-Token": token}

    async def _request(
        self, method: str, path: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        try:
            async with self._session.request(
                method,
                f"{self._base}{path}",
                params=params,
                headers=self._headers,
                timeout=ClientTimeout(total=10, connect=5),
            ) as resp:
                if resp.status in (401, 403):
                    raise PlexAuthError("Plex rejected the token")
                resp.raise_for_status()
                if method != "GET":
                    return {}
                body = await resp.json(content_type=None)
                return body["MediaContainer"]
        except (ClientError, TimeoutError, ValueError, KeyError, TypeError) as err:
            raise PlexError(f"{type(err).__name__}: {err}") from err

    async def info(self) -> ServerInfo:
        """Return identity and version. Needs a valid token."""
        data = await self._request("GET", "/")
        try:
            return ServerInfo(
                machine_id=data["machineIdentifier"],
                name=data.get("friendlyName") or "Plex",
                version=data["version"],
                platform=data.get("platform", ""),
            )
        except KeyError as err:
            raise PlexError(f"Missing {err} in Plex response") from err

    async def sessions(self) -> list[Session]:
        """Return what is playing, on which device and for whom."""
        data = await self._request("GET", "/status/sessions")
        return [_session(item) for item in data.get("Metadata") or []]

    async def thumbnail(self, art: str, width: int, height: int) -> tuple[bytes, str]:
        """Return a resized poster or cover from Plex, and its content type."""
        try:
            async with self._session.get(
                f"{self._base}/photo/:/transcode",
                params={
                    "url": art,
                    "width": width,
                    "height": height,
                    "minSize": 1,
                    "upscale": 1,
                },
                headers=self._headers | {"Accept": "image/*"},
                timeout=ClientTimeout(total=15, connect=5),
            ) as resp:
                resp.raise_for_status()
                kind = resp.content_type
                if not kind.startswith("image/"):
                    raise PlexError(f"Plex sent {kind}, not an image")
                body = await resp.content.read(MAX_IMAGE + 1)
                if len(body) > MAX_IMAGE:
                    raise PlexError("Image too large")
                return body, kind
        except (ClientError, TimeoutError) as err:
            raise PlexError(f"{type(err).__name__}: {err}") from err

    async def updater_status(self) -> UpdaterStatus:
        """Return the state of the built-in updater."""
        data = await self._request("GET", "/updater/status")
        release = next(iter(data.get("Release") or []), {})
        return UpdaterStatus(
            # JSON booleans normally, but some builds send "0"/"1".
            can_install=data.get("canInstall") in (True, 1, "1"),
            version=release.get("version"),
            state=release.get("state"),
        )

    async def updater_download(self) -> None:
        """Check for an update and start downloading it."""
        await self._request("PUT", "/updater/check", {"download": 1})

    async def updater_apply(self) -> None:
        """Install the downloaded update. Plex restarts itself."""
        await self._request("PUT", "/updater/apply", {"tonight": 0, "skip": 0})


async def fetch_releases(
    session: ClientSession, token: str | None
) -> dict[str, Release]:
    """Return the latest release per platform from plex.tv.

    A token selects the Plex Pass channel. This does not involve the server, so
    it works while the server is powered off.
    """
    try:
        async with session.get(
            DOWNLOADS_URL,
            params={"channel": "plexpass"} if token else None,
            headers={"X-Plex-Token": token} if token else None,
            timeout=ClientTimeout(total=30),
        ) as resp:
            resp.raise_for_status()
            computers = (await resp.json(content_type=None))["computer"]
        return {
            platform.lower(): Release(
                version=item["version"],
                released=(
                    datetime.fromtimestamp(int(item["release_date"]), UTC)
                    if item.get("release_date")
                    else None
                ),
                added=_notes(item.get("items_added")),
                fixed=_notes(item.get("items_fixed")),
            )
            for platform, item in computers.items()
            if item.get("version")
        }
    except ClientResponseError as err:
        # Do not include the request in the message: it carries the token.
        raise PlexError(f"plex.tv returned HTTP {err.status}") from err
    except (
        ClientError,
        TimeoutError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as err:
        raise PlexError(f"plex.tv: {type(err).__name__}: {err}") from err


def _session(item: dict[str, Any]) -> Session:
    """Describe one entry of /status/sessions."""
    kind = item.get("type", "")
    title = item.get("title") or "Unknown"
    detail = None
    if kind == "episode" and item.get("grandparentTitle"):
        number = ""
        if item.get("parentIndex") is not None and item.get("index") is not None:
            number = f"S{item['parentIndex']} E{item['index']} · "
        title, detail = item["grandparentTitle"], f"{number}{title}"
    elif kind == "track":
        detail = item.get("grandparentTitle") or item.get("parentTitle")
    elif item.get("year"):
        detail = str(item["year"])
    player = item.get("Player") or {}
    progress = None
    if item.get("duration") and item.get("viewOffset") is not None:
        progress = min(100, round(100 * item["viewOffset"] / item["duration"]))
    return Session(
        title=title,
        detail=detail,
        media_type=kind,
        device=player.get("title") or player.get("product") or "Unknown device",
        user=(item.get("User") or {}).get("title"),
        state=player.get("state") or "playing",
        progress=progress,
        key=str(item["sessionKey"]) if item.get("sessionKey") is not None else None,
        # Show poster for episodes, album cover for tracks, own poster otherwise.
        art=(
            item.get("grandparentThumb")
            if kind == "episode"
            else item.get("parentThumb")
            if kind == "track"
            else None
        )
        or item.get("thumb"),
    )


def _notes(value: Any) -> str:
    if isinstance(value, list):
        return "\n".join(str(item) for item in value)
    return str(value or "")


def release_for_platform(
    releases: dict[str, Release] | None, platform: str | None
) -> Release | None:
    """Match the platform Plex reports (e.g. 'MacOSX') to a feed key ('macos')."""
    if not releases or not platform:
        return None
    name = platform.lower()
    return next(
        (rel for key, rel in releases.items() if name.startswith(key)),
        None,
    )
