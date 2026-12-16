"""Constants for the Plex Wake-on-LAN integration."""

from datetime import timedelta
import logging

from homeassistant.const import Platform

DOMAIN = "plex_wol"
LOGGER = logging.getLogger(__package__)
PLATFORMS = [Platform.SENSOR, Platform.SWITCH, Platform.UPDATE]

DOCS_URL = "https://github.com/digitui/ha-plex-wol"

# Config entry data
CONF_USE_HELPER = "use_helper"
CONF_SSH_PORT = "ssh_port"
CONF_SSH_USERNAME = "ssh_username"
CONF_SSH_PRIVATE_KEY = "ssh_private_key"
CONF_SSH_HOST_KEY = "ssh_host_key"
CONF_WOL_PORT = "wol_port"

# Config entry options
CONF_CHANNEL = "channel"
CONF_OFF_MODE = "off_mode"
CONF_PROTECT_STREAMS = "protect_streams"
CONF_WAKE_TIMEOUT = "wake_timeout"

CHANNEL_PUBLIC = "public"
CHANNEL_PLEXPASS = "plexpass"
OFF_MODE_SHUTDOWN = "shutdown"
OFF_MODE_SUSPEND = "suspend"

DEFAULT_PORT = 32400
DEFAULT_SSH_PORT = 22
DEFAULT_SSH_USERNAME = "plexwol"
DEFAULT_WOL_PORT = 9
DEFAULT_BROADCAST = "255.255.255.255"
DEFAULT_WAKE_TIMEOUT = 180

SCAN_INTERVAL = timedelta(seconds=30)
# Used while the server is waking, shutting down or updating.
FAST_SCAN_INTERVAL = timedelta(seconds=5)
RELEASE_SCAN_INTERVAL = timedelta(hours=6)

SHUTDOWN_TIMEOUT = 180
UPDATE_TIMEOUT = 20 * 60
