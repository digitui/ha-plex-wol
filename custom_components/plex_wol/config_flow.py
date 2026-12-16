"""Config flow.

Three steps: reach Plex, reach the helper over SSH, confirm Wake-on-LAN details.
Reconfiguring walks through the same steps with the current values filled in.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    CONF_BROADCAST_ADDRESS,
    CONF_HOST,
    CONF_MAC,
    CONF_PORT,
    CONF_SSL,
    CONF_TOKEN,
    CONF_VERIFY_SSL,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .const import (
    CHANNEL_PLEXPASS,
    CHANNEL_PUBLIC,
    CONF_CHANNEL,
    CONF_OFF_MODE,
    CONF_PROTECT_STREAMS,
    CONF_SSH_HOST_KEY,
    CONF_SSH_PORT,
    CONF_SSH_PRIVATE_KEY,
    CONF_SSH_USERNAME,
    CONF_USE_HELPER,
    CONF_WAKE_TIMEOUT,
    CONF_WOL_PORT,
    DEFAULT_BROADCAST,
    DEFAULT_PORT,
    DEFAULT_SSH_PORT,
    DEFAULT_SSH_USERNAME,
    DEFAULT_WAKE_TIMEOUT,
    DEFAULT_WOL_PORT,
    DOCS_URL,
    DOMAIN,
    OFF_MODE_SHUTDOWN,
    OFF_MODE_SUSPEND,
)
from .helper import (
    Helper,
    HelperAuthError,
    HelperConnectionError,
    HelperError,
    fingerprint,
    generate_key,
    public_key,
)
from .plex_api import PlexAuthError, PlexError, PlexServer, ServerInfo

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

PLEX_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): cv.port,
        vol.Required(CONF_TOKEN): PASSWORD,
        vol.Required(CONF_SSL, default=False): bool,
        vol.Required(CONF_VERIFY_SSL, default=True): bool,
    }
)
HELPER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USE_HELPER, default=True): bool,
        vol.Required(CONF_SSH_USERNAME, default=DEFAULT_SSH_USERNAME): str,
        vol.Required(CONF_SSH_PORT, default=DEFAULT_SSH_PORT): cv.port,
    }
)
WOL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_MAC): str,
        vol.Required(CONF_BROADCAST_ADDRESS, default=DEFAULT_BROADCAST): str,
        vol.Required(CONF_WOL_PORT, default=DEFAULT_WOL_PORT): cv.port,
    }
)
OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_OFF_MODE, default=OFF_MODE_SHUTDOWN): SelectSelector(
            SelectSelectorConfig(
                options=[OFF_MODE_SHUTDOWN, OFF_MODE_SUSPEND],
                translation_key=CONF_OFF_MODE,
            )
        ),
        vol.Required(CONF_PROTECT_STREAMS, default=True): bool,
        vol.Required(CONF_CHANNEL, default=CHANNEL_PUBLIC): SelectSelector(
            SelectSelectorConfig(
                options=[CHANNEL_PUBLIC, CHANNEL_PLEXPASS],
                translation_key=CONF_CHANNEL,
            )
        ),
        vol.Required(CONF_WAKE_TIMEOUT, default=DEFAULT_WAKE_TIMEOUT): vol.All(
            NumberSelector(
                NumberSelectorConfig(
                    min=30,
                    max=900,
                    step=10,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Coerce(int),
        ),
    }
)


class PlexWolConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle setup, reconfiguration and an expired token."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise."""
        self._data: dict[str, Any] = {}
        self._title = "Plex"
        self._helper_info: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> PlexWolOptionsFlow:
        """Return the options flow."""
        return PlexWolOptionsFlow()

    async def _check_plex(
        self, data: Mapping[str, Any], errors: dict[str, str]
    ) -> ServerInfo | None:
        server = PlexServer(
            async_get_clientsession(self.hass, verify_ssl=data[CONF_VERIFY_SSL]),
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_SSL],
            data[CONF_TOKEN],
        )
        try:
            return await server.info()
        except PlexAuthError:
            errors["base"] = "invalid_auth"
        except PlexError:
            errors["base"] = "cannot_connect"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Connect to Plex."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_HOST] = user_input[CONF_HOST].strip()
            if info := await self._check_plex(user_input, errors):
                await self.async_set_unique_id(info.machine_id)
                if self.source == SOURCE_RECONFIGURE:
                    self._abort_if_unique_id_mismatch(reason="wrong_server")
                else:
                    self._abort_if_unique_id_configured()
                self._title = info.name
                self._data.update(user_input)
                return await self.async_step_helper()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                PLEX_SCHEMA, user_input or self._data
            ),
            errors=errors,
            description_placeholders={
                "token_url": "https://support.plex.tv/articles/204059436"
            },
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start again from the stored values, keeping the SSH key."""
        self._data = dict(self._get_reconfigure_entry().data)
        return await self.async_step_user()

    async def async_step_helper(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the key to install on the server, then try it."""
        if CONF_SSH_PRIVATE_KEY not in self._data:
            private, _ = await self.hass.async_add_executor_job(generate_key)
            self._data[CONF_SSH_PRIVATE_KEY] = private
        public = public_key(self._data[CONF_SSH_PRIVATE_KEY])

        errors: dict[str, str] = {}
        detail = ""
        if user_input is not None and not user_input[CONF_USE_HELPER]:
            self._data.update(user_input)
            self._data[CONF_SSH_HOST_KEY] = None
            return await self.async_step_wol()
        if user_input is not None:
            helper = Helper(
                self._data[CONF_HOST],
                user_input[CONF_SSH_PORT],
                user_input[CONF_SSH_USERNAME],
                self._data[CONF_SSH_PRIVATE_KEY],
                None,
            )
            try:
                self._helper_info = await helper.run("info")
            except HelperConnectionError:
                errors["base"] = "ssh_cannot_connect"
            except HelperAuthError:
                errors["base"] = "ssh_auth"
            except HelperError as err:
                errors["base"] = "helper_error"
                detail = str(err)
            else:
                self._data.update(user_input)
                self._data[CONF_SSH_HOST_KEY] = helper.host_key
                return await self.async_step_wol()
        return self.async_show_form(
            step_id="helper",
            data_schema=self.add_suggested_values_to_schema(
                HELPER_SCHEMA, user_input or self._data
            ),
            errors=errors,
            description_placeholders={
                "docs_url": f"{DOCS_URL}#2-prepare-the-server",
                "public_key": public,
                "detail": detail,
            },
        )

    async def async_step_wol(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the Wake-on-LAN details the helper found."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_MAC] = format_mac(user_input[CONF_MAC].strip())
            try:
                cv.matches_regex(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")(
                    user_input[CONF_MAC]
                )
            except vol.Invalid:
                errors[CONF_MAC] = "invalid_mac"
            else:
                self._data.update(user_input)
                if self.source == SOURCE_RECONFIGURE:
                    return self.async_update_reload_and_abort(
                        self._get_reconfigure_entry(), data=self._data
                    )
                return self.async_create_entry(title=self._title, data=self._data)

        found = {
            CONF_MAC: self._helper_info.get("mac"),
            CONF_BROADCAST_ADDRESS: self._helper_info.get("broadcast"),
        }
        return self.async_show_form(
            step_id="wol",
            data_schema=self.add_suggested_values_to_schema(
                WOL_SCHEMA,
                user_input
                or self._data | {key: value for key, value in found.items() if value},
            ),
            errors=errors,
            description_placeholders={
                "summary": self._summary(),
            },
        )

    def _summary(self) -> str:
        """Describe what the helper found."""
        if not self._data[CONF_SSH_HOST_KEY]:
            return ""
        info = self._helper_info
        return (
            f"{'✅' if info.get('wol_armed') else '⚠️'} "
            f"**{info.get('interface')}**: {info.get('wol_detail')}\n\n"
            f"SSH: `{fingerprint(self._data[CONF_SSH_HOST_KEY])}`"
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Plex rejected the token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new token."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            if info := await self._check_plex({**entry.data, **user_input}, errors):
                await self.async_set_unique_id(info.machine_id)
                self._abort_if_unique_id_mismatch(reason="wrong_server")
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): PASSWORD}),
            errors=errors,
        )


class PlexWolOptionsFlow(OptionsFlowWithReload):
    """Handle options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
