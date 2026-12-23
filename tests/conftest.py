"""Fixtures: a real HTTP fake of Plex and a real SSH server faking the helper."""

import json

from aiohttp import web
import asyncssh
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.plex_wol import coordinator as coordinator_module
from custom_components.plex_wol.helper import generate_key, public_key

OLD, NEW = "1.43.2.10687-563d026ea", "1.43.5.11029-aaaaaaaaa"
FEED = {
    "computer": {
        "Linux": {
            "version": NEW,
            "release_date": 1760000000,
            "items_added": "New thing",
            "items_fixed": "Bug one\nBug two",
            "releases": [],
        },
        "MacOS": {"version": "1.0.0.1-x"},
    }
}


@pytest.fixture(autouse=True)
def _enable(enable_custom_integrations, socket_enabled):
    """Load custom integrations and allow localhost sockets."""


class World:
    """The pretend server."""

    def __init__(self):
        self.version = OLD
        self.platform = "Linux"
        self.streams = 0
        self.sessions = None
        self.images = []
        self.token = "secret"
        self.can_install = False
        self.state = "available"
        self.verbs = []
        self.packets = []
        self.helper_error = None
        self.boot_on_packet = True
        self._runner = None
        self._ssh = None
        self.private, _ = generate_key()
        self.host_private, _ = generate_key()
        self.plex_port = self.ssh_port = 0

    @property
    def is_on(self):
        return self._runner is not None

    async def _root(self, request):
        if request.headers.get("X-Plex-Token") != self.token:
            return web.Response(status=401)
        return self._json(
            machineIdentifier="machine",
            friendlyName="Den",
            version=self.version,
            platform=self.platform,
        )

    def _json(self, **data):
        return web.json_response({"MediaContainer": data})

    async def _updater(self, request):
        return self._json(
            canInstall=self.can_install,
            Release=[{"version": NEW, "state": self.state}],
        )

    async def _check(self, request):
        assert request.query["download"] == "1"
        self.state = "downloaded"
        return web.Response()

    async def _apply(self, request):
        self.version = NEW
        return web.Response()

    async def _process(self, process):
        verb = process.command
        self.verbs.append(verb)
        if self.helper_error:
            answer = {"ok": False, "error": self.helper_error}
        else:
            answer = {"ok": True}
        if verb == "info":
            answer |= {
                "mac": "AA:BB:CC:DD:EE:FF",
                "broadcast": "192.168.1.255",
                "interface": "eno1",
                "wol_armed": True,
                "wol_detail": "armed",
            }
        elif verb == "update-status":
            self.version = NEW
            answer |= {"state": "done", "changed": True}
        process.stdout.write(json.dumps(answer) + "\n")
        process.exit(0 if answer["ok"] else 1)

    async def power_on(self):
        app = web.Application()
        app.router.add_get("/", self._root)

        async def sessions(request):
            items = self.sessions or [
                {"type": "movie", "title": f"Film {n}", "Player": {"title": "TV"}}
                for n in range(self.streams)
            ]
            return self._json(size=len(items), Metadata=items)

        app.router.add_get("/status/sessions", sessions)

        async def transcode(request):
            if request.headers.get("X-Plex-Token") != self.token:
                return web.Response(status=401)
            self.images.append(request.query["url"])
            return web.Response(
                body=b"JPEG" + request.query["url"].encode(), content_type="image/jpeg"
            )

        app.router.add_get("/photo/:/transcode", transcode)
        app.router.add_get("/updater/status", self._updater)
        app.router.add_put("/updater/check", self._check)
        app.router.add_put("/updater/apply", self._apply)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", self.plex_port)
        await site.start()
        self.plex_port = site._server.sockets[0].getsockname()[1]
        self._ssh = await asyncssh.listen(
            "127.0.0.1",
            self.ssh_port,
            server_host_keys=[asyncssh.import_private_key(self.host_private)],
            authorized_client_keys=asyncssh.import_authorized_keys(
                public_key(self.private)
            ),
            process_factory=self._process,
            reuse_address=True,
        )
        self.ssh_port = self._ssh.get_port()

    async def power_off(self):
        if self._runner:
            await self._runner.cleanup()
            self._ssh.close()
            await self._ssh.wait_closed()
            self._runner = self._ssh = None

    def packet(self, mac, broadcast, port):
        self.packets.append((mac, broadcast, port))


@pytest.fixture
async def world(hass, monkeypatch):
    """Provide a running server with fast polling."""
    server = World()
    await server.power_on()

    async def fast_sleep(_):
        if server.packets and server.boot_on_packet and not server.is_on:
            await server.power_on()

    async def host_is_up(self):
        return server.is_on

    async def releases(session, token):
        server.feed_token = token
        from custom_components.plex_wol.plex_api import Release

        return {
            key.lower(): Release(
                val["version"],
                None,
                val.get("items_added", ""),
                val.get("items_fixed", ""),
            )
            for key, val in FEED["computer"].items()
        }

    monkeypatch.setattr(coordinator_module, "send_magic_packet", server.packet)
    monkeypatch.setattr(coordinator_module, "fetch_releases", releases)
    monkeypatch.setattr(coordinator_module.asyncio, "sleep", fast_sleep)
    # A refused connection on localhost means "up"; a real powered-off host times out.
    monkeypatch.setattr(coordinator_module.ServerCoordinator, "_host_is_up", host_is_up)
    yield server
    await server.power_off()


@pytest.fixture
def make_entry(hass, world):
    """Return a factory for configured entries."""

    def factory(helper=True, **options):
        host_key = public_key(world.host_private)
        entry = MockConfigEntry(
            domain="plex_wol",
            title="Den",
            unique_id="machine",
            data={
                "host": "127.0.0.1",
                "port": world.plex_port,
                "token": "secret",
                "ssl": False,
                "verify_ssl": True,
                "use_helper": helper,
                "ssh_username": "plexwol",
                "ssh_port": world.ssh_port,
                "ssh_private_key": world.private,
                "ssh_host_key": host_key if helper else None,
                "mac": "aa:bb:cc:dd:ee:ff",
                "broadcast_address": "192.168.1.255",
                "wol_port": 9,
            },
            options=options,
        )
        entry.add_to_hass(hass)
        return entry

    return factory
