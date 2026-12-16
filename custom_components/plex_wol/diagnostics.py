"""Diagnostics."""

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_MAC, CONF_TOKEN
from homeassistant.core import HomeAssistant

from .const import CONF_SSH_HOST_KEY, CONF_SSH_PRIVATE_KEY
from .coordinator import PlexWolConfigEntry
from .helper import HelperError

TO_REDACT = {CONF_TOKEN, CONF_SSH_PRIVATE_KEY, CONF_SSH_HOST_KEY, CONF_MAC}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PlexWolConfigEntry
) -> dict[str, Any]:
    """Return diagnostics, including what the server helper reports."""
    server = entry.runtime_data.server
    helper: dict[str, Any] = {}
    try:
        if server.helper:
            helper = async_redact_data(await server.helper.run("info"), TO_REDACT)
    except HelperError as err:
        helper = {"error": str(err)}
    return {
        "data": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "state": asdict(server.data),
        "helper": helper,
    }
