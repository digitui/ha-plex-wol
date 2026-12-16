"""SSH client for the plex-wol helper that runs on the server.

The key Home Assistant holds is restricted on the server to a handful of fixed
verbs, so this client never sends shell commands.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import asyncssh

CONNECT_TIMEOUT = 10
COMMAND_TIMEOUT = 45


class HelperError(Exception):
    """The helper ran and reported a problem."""


class HelperConnectionError(HelperError):
    """The server could not be reached over SSH."""


class HelperAuthError(HelperError):
    """The server does not accept our key."""


class HelperHostKeyError(HelperError):
    """The server's SSH host key is not the one seen during setup."""


def generate_key() -> tuple[str, str]:
    """Return a new (private, public) key pair."""
    key = asyncssh.generate_private_key(
        "ssh-ed25519", comment="home-assistant-plex-wol"
    )
    return (
        key.export_private_key().decode(),
        key.export_public_key().decode().strip(),
    )


def public_key(private_key: str) -> str:
    """Return the public half of a stored private key."""
    key = asyncssh.import_private_key(private_key)
    key.set_comment("home-assistant-plex-wol")
    return key.export_public_key().decode().strip()


class Helper:
    """Runs verbs on the server-side helper."""

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        private_key: str,
        host_key: str | None,
    ) -> None:
        """Initialise. Without a host key, the first one offered is recorded."""
        self._host = host
        self._port = port
        self._username = username
        self._private_key = private_key
        self.host_key = host_key

    async def run(self, verb: str) -> dict[str, Any]:
        """Run a verb and return the helper's JSON answer."""
        known_hosts = None
        if self.host_key:
            known_hosts = ([asyncssh.import_public_key(self.host_key)], [], [])
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT + COMMAND_TIMEOUT):
                async with asyncssh.connect(
                    self._host,
                    self._port,
                    username=self._username,
                    client_keys=[asyncssh.import_private_key(self._private_key)],
                    known_hosts=known_hosts,
                    connect_timeout=CONNECT_TIMEOUT,
                    login_timeout=CONNECT_TIMEOUT,
                    # Never pick up keys, agents or config from the HA host.
                    config=None,
                    agent_path=None,
                    x509_trusted_certs=None,
                    x509_trusted_cert_paths=None,
                    preferred_auth="publickey",
                ) as conn:
                    if not self.host_key:
                        key = conn.get_server_host_key()
                        assert key is not None
                        self.host_key = key.export_public_key().decode().strip()
                    result = await conn.run(verb, check=False)
        except asyncssh.HostKeyNotVerifiable as err:
            raise HelperHostKeyError(
                "The server's SSH host key has changed since setup"
            ) from err
        except asyncssh.PermissionDenied as err:
            raise HelperAuthError("The server refused the SSH key") from err
        except (OSError, TimeoutError, asyncssh.Error) as err:
            raise HelperConnectionError(
                f"SSH to {self._host}:{self._port} failed: {err or type(err).__name__}"
            ) from err

        lines = str(result.stdout or "").strip().splitlines()
        try:
            answer = json.loads(lines[-1])
            ok = answer["ok"]
        except (IndexError, ValueError, KeyError, TypeError) as err:
            detail = str(result.stderr or "").strip()[-300:]
            raise HelperError(
                f"Unexpected answer from the server helper: {detail or lines[-1:]}"
            ) from err
        if not ok:
            raise HelperError(answer.get("error", "Unknown helper error"))
        return answer


def fingerprint(host_key: str) -> str:
    """Return the SHA256 fingerprint of a host key."""
    return asyncssh.import_public_key(host_key).get_fingerprint()
