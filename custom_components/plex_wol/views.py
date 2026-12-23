"""Serves Plex artwork to the dashboard card.

Plex artwork needs the Plex token, which must never reach the browser, so Home
Assistant fetches it. Only artwork of what is playing right now can be asked for.
"""

from __future__ import annotations

from hashlib import sha256
from http import HTTPStatus

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState

from .const import DOMAIN
from .plex_api import PlexError, Session

THUMB_URL = f"/api/{DOMAIN}/{{entry_id}}/thumb/{{key}}/{{digest}}"
WIDTH, HEIGHT = 160, 240


def image_url(entry_id: str, session: Session) -> str | None:
    """Return the card's address for a session's artwork."""
    if not session.key or not session.art:
        return None
    # Changes when the artwork does, so browsers do not show a stale picture.
    digest = sha256(session.art.encode()).hexdigest()[:12]
    return THUMB_URL.format(entry_id=entry_id, key=session.key, digest=digest)


class ThumbnailView(HomeAssistantView):
    """Artwork for one playing session. Signed in users only."""

    url = THUMB_URL
    name = f"api:{DOMAIN}:thumb"
    requires_auth = True

    async def get(
        self, request: web.Request, entry_id: str, key: str, digest: str
    ) -> web.Response:
        """Fetch the artwork from Plex."""
        hass = request.app["hass"]
        entry = hass.config_entries.async_get_entry(entry_id)
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            return web.Response(status=HTTPStatus.NOT_FOUND)
        server = entry.runtime_data.server
        session = next(
            (
                item
                for item in server.data.sessions
                if item.key == key and image_url(entry_id, item) == request.path
            ),
            None,
        )
        if session is None or session.art is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        try:
            body, kind = await server.plex.thumbnail(session.art, WIDTH, HEIGHT)
        except PlexError:
            return web.Response(status=HTTPStatus.BAD_GATEWAY)
        return web.Response(
            body=body,
            content_type=kind,
            headers={"Cache-Control": "private, max-age=3600"},
        )
