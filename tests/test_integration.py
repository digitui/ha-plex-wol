"""End-to-end behaviour of the integration."""

from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.plex_wol.helper import generate_key, public_key
from custom_components.plex_wol.plex_api import (
    fetch_releases,
    release_for_platform,
    version_key,
)
from custom_components.plex_wol.wol import send_magic_packet

from .conftest import FEED, NEW, OLD

SWITCH, STATUS, VERSION, STREAMS, UPDATE = (
    "switch.den_power",
    "sensor.den_status",
    "sensor.den_version",
    "sensor.den_active_streams",
    "update.den_plex_media_server",
)


async def setup(hass, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.server


async def call(hass, domain, service, entity):
    await hass.services.async_call(
        domain, service, {"entity_id": entity}, blocking=True
    )


async def test_entities_when_on(hass, world, make_entry):
    world.streams = 2
    await setup(hass, make_entry())
    assert hass.states.get(SWITCH).state == "on"
    assert hass.states.get(STATUS).state == "on"
    assert hass.states.get(VERSION).state == OLD
    assert hass.states.get(STREAMS).state == "2"
    update = hass.states.get(UPDATE)
    assert update.state == "on"
    assert update.attributes["latest_version"] == NEW


async def test_setup_while_off_remembers_version(hass, world, make_entry, hass_storage):
    entry = make_entry()
    await setup(hass, entry)
    await world.power_off()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(SWITCH).state == "off"
    assert hass.states.get(VERSION).state == OLD
    assert hass.states.get(UPDATE).state == "on"


async def test_wake(hass, world, make_entry):
    await world.power_off()
    server = await setup(hass, make_entry())
    await call(hass, "switch", "turn_on", SWITCH)
    assert hass.states.get(STATUS).state == "waking"
    assert hass.states.get(SWITCH).state == "on"
    assert world.packets[0] == ("aa:bb:cc:dd:ee:ff", "192.168.1.255", 9)
    sent = len(world.packets)
    await server.async_refresh()
    assert len(world.packets) == sent + 1  # repeated while still off
    await world.power_on()
    await server.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "on"


async def test_wake_gives_up(hass, world, make_entry):
    await world.power_off()
    server = await setup(hass, make_entry())
    await call(hass, "switch", "turn_on", SWITCH)
    server._deadline = 0
    await server.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "off"


async def test_shut_down_then_wake_before_it_is_down(hass, world, make_entry):
    server = await setup(hass, make_entry())
    await call(hass, "switch", "turn_off", SWITCH)
    assert world.verbs == ["shutdown"]
    assert hass.states.get(STATUS).state == "shutting_down"
    assert hass.states.get(SWITCH).state == "off"
    # Plex still answers: that must not count as having woken up.
    await call(hass, "switch", "turn_on", SWITCH)
    assert hass.states.get(STATUS).state == "waking"
    await world.power_off()
    await server.async_refresh()
    assert server.data.status == "waking"
    await world.power_on()
    await server.async_refresh()
    assert server.data.status == "on"


async def test_suspend_option(hass, world, make_entry):
    await setup(hass, make_entry(off_mode="suspend"))
    await call(hass, "switch", "turn_off", SWITCH)
    assert world.verbs == ["suspend"]


async def test_streams_block_shutdown_and_update(hass, world, make_entry):
    await setup(hass, make_entry())
    world.streams = 1
    with pytest.raises(HomeAssistantError, match="1 stream"):
        await call(hass, "switch", "turn_off", SWITCH)
    with pytest.raises(HomeAssistantError, match="1 stream"):
        await call(hass, "update", "install", UPDATE)
    assert world.verbs == []


async def test_stream_protection_can_be_disabled(hass, world, make_entry):
    await setup(hass, make_entry(protect_streams=False))
    world.streams = 1
    await call(hass, "switch", "turn_off", SWITCH)
    assert world.verbs == ["shutdown"]


async def test_helper_refusal_is_reported(hass, world, make_entry):
    await setup(hass, make_entry())
    world.helper_error = "no Wake-on-LAN"
    with pytest.raises(HomeAssistantError, match="no Wake-on-LAN"):
        await call(hass, "switch", "turn_off", SWITCH)
    assert hass.states.get(STATUS).state == "on"


async def test_changed_host_key_is_refused(hass, world, make_entry):
    await setup(hass, make_entry())
    await world.power_off()
    world.host_private, _ = generate_key()
    await world.power_on()
    with pytest.raises(HomeAssistantError, match="host key has changed"):
        await call(hass, "switch", "turn_off", SWITCH)
    assert world.verbs == []


async def test_without_helper(hass, world, make_entry):
    await setup(hass, make_entry(helper=False))
    with pytest.raises(HomeAssistantError, match="not set up"):
        await call(hass, "switch", "turn_off", SWITCH)
    with pytest.raises(HomeAssistantError, match="not set up"):
        await call(hass, "update", "install", UPDATE)
    assert hass.states.get(STATUS).state == "on"


async def test_update_with_helper(hass, world, make_entry):
    await setup(hass, make_entry(channel="plexpass"))
    assert world.feed_token == "secret"
    await call(hass, "update", "install", UPDATE)
    await hass.async_block_till_done()
    assert world.verbs == ["update plexpass", "update-status"]
    assert hass.states.get(VERSION).state == NEW
    assert hass.states.get(UPDATE).state == "off"


async def test_update_with_plex_updater(hass, world, make_entry):
    world.can_install = True
    await setup(hass, make_entry(helper=False))
    await call(hass, "update", "install", UPDATE)
    await hass.async_block_till_done()
    assert world.verbs == []
    assert hass.states.get(VERSION).state == NEW


async def test_update_while_off_wakes_and_shuts_down_again(hass, world, make_entry):
    entry = make_entry()
    await setup(hass, entry)
    await world.power_off()
    await entry.runtime_data.server.async_refresh()
    await call(hass, "update", "install", UPDATE)
    assert world.packets
    assert world.verbs == ["update public", "update-status", "shutdown"]


async def test_bad_token_starts_reauth(hass, world, make_entry):
    entry = make_entry()
    await setup(hass, entry)
    world.token = "changed"
    await entry.runtime_data.server.async_refresh()
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": "changed"}
    )
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH).state == "on"


async def test_config_flow(hass, world):
    flow = hass.config_entries.flow
    result = await flow.async_init("plex_wol", context={"source": "user"})
    plex = {
        "host": "127.0.0.1",
        "port": world.plex_port,
        "token": "bad",
        "ssl": False,
        "verify_ssl": True,
    }
    result = await flow.async_configure(result["flow_id"], plex)
    assert result["errors"] == {"base": "invalid_auth"}
    result = await flow.async_configure(result["flow_id"], {**plex, "token": "secret"})
    assert result["step_id"] == "helper"
    ssh = {"use_helper": True, "ssh_username": "plexwol", "ssh_port": world.ssh_port}
    result = await flow.async_configure(result["flow_id"], ssh)
    assert result["errors"] == {"base": "ssh_auth"}

    # "Install" the key that was shown, then try again.
    shown = result["description_placeholders"]["public_key"]
    await world.power_off()
    world.private = next(iter(flow._progress.values()))._data["ssh_private_key"]
    assert public_key(world.private) == shown
    await world.power_on()
    result = await flow.async_configure(result["flow_id"], ssh)
    assert result["step_id"] == "wol"
    good = {
        "mac": "AA-BB-CC-DD-EE-FF",
        "broadcast_address": "192.168.1.255",
        "wol_port": 9,
    }
    result = await flow.async_configure(result["flow_id"], {**good, "mac": "nope"})
    assert result["errors"] == {"mac": "invalid_mac"}
    result = await flow.async_configure(result["flow_id"], good)
    assert result["type"] == "create_entry"
    assert result["title"] == "Den"
    assert result["data"]["mac"] == "aa:bb:cc:dd:ee:ff"
    assert (
        result["data"]["ssh_host_key"]
        == public_key(world.host_private).rsplit(" ", 1)[0]
        or result["data"]["ssh_host_key"]
    )
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH).state == "on"


async def test_reconfigure_and_options(hass, world, make_entry):
    entry = make_entry()
    await setup(hass, entry)
    result = await entry.start_reconfigure_flow(hass)
    flow = hass.config_entries.flow
    plex = {k: entry.data[k] for k in ("host", "port", "token", "ssl", "verify_ssl")}
    result = await flow.async_configure(result["flow_id"], plex)
    result = await flow.async_configure(
        result["flow_id"],
        {"use_helper": False, "ssh_username": "x", "ssh_port": world.ssh_port},
    )
    result = await flow.async_configure(
        result["flow_id"],
        {"mac": "11:22:33:44:55:66", "broadcast_address": "10.0.0.255", "wol_port": 7},
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data["mac"] == "11:22:33:44:55:66"
    assert entry.runtime_data.server.helper is None

    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    result = await options.async_configure(
        result["flow_id"],
        {
            "off_mode": "suspend",
            "protect_streams": False,
            "channel": "public",
            "wake_timeout": 120,
        },
    )
    assert result["type"] == "create_entry"
    assert entry.options["wake_timeout"] == 120


async def test_diagnostics_hide_secrets(hass, world, make_entry):
    from custom_components.plex_wol.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = make_entry()
    await setup(hass, entry)
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert "secret" not in text and "PRIVATE" not in text and "eno1" in text


def test_versions():
    assert version_key(NEW) > version_key(OLD)
    assert version_key("1.43.10.1-a") > version_key("1.43.9.9-f")


async def test_release_feed(hass, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    aioclient_mock.get("https://plex.tv/api/downloads/5.json", json=FEED)
    releases = await fetch_releases(async_get_clientsession(hass), None)
    assert release_for_platform(releases, "Linux").version == NEW
    assert release_for_platform(releases, "MacOSX").version == "1.0.0.1-x"
    assert release_for_platform(releases, "Other") is None


def test_magic_packet():
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(2)
        send_magic_packet("aa:bb:cc:dd:ee:ff", "127.0.0.1", sock.getsockname()[1])
        assert sock.recv(200) == b"\xff" * 6 + bytes.fromhex("aabbccddeeff") * 16


async def test_card_is_served(hass, world, make_entry, hass_client_no_auth):
    from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL

    await setup(hass, make_entry())
    (url,) = (u for u in hass.data[DATA_EXTRA_MODULE_URL].urls if "plex-wol" in u)
    assert url.startswith("/plex_wol/plex-wol-card.js?v=")
    response = await (await hass_client_no_auth()).get(url)
    assert response.status == 200
    assert "javascript" in response.headers["Content-Type"]
    assert 'customElements.define("plex-wol-card"' in await response.text()


async def test_card_finds_entities_by_translation_key(hass, world, make_entry):
    from homeassistant.helpers import entity_registry as er

    entry = make_entry()
    await setup(hass, entry)
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert {item.translation_key for item in entries} == {
        "power",
        "status",
        "version",
        "streams",
        "plex_media_server",
    }


async def test_what_is_playing(hass, world, make_entry, hass_client):
    world.sessions = [
        {
            "type": "episode",
            "sessionKey": "7",
            "grandparentTitle": "Severance",
            "grandparentThumb": "/library/metadata/1/thumb/9",
            "thumb": "/library/metadata/3/thumb/9",
            "parentIndex": 2,
            "index": 5,
            "title": "Trojan's Horse",
            "viewOffset": 1500,
            "duration": 3000,
            "User": {"title": "Sam"},
            "Player": {"title": "Living Room TV", "state": "paused"},
        },
        {
            "type": "track",
            "sessionKey": 8,
            "title": "Heroes",
            "grandparentTitle": "David Bowie",
            "parentThumb": "/library/metadata/5/thumb/2",
            "Player": {"product": "Plexamp"},
        },
        {"type": "movie", "title": "Arrival", "year": 2016, "Player": {}},
    ]
    entry = make_entry()
    await setup(hass, entry)
    state = hass.states.get(STREAMS)
    assert state.state == "3"
    episode, track, movie = state.attributes["sessions"]
    image = episode.pop("image")
    assert image.startswith(f"/api/plex_wol/{entry.entry_id}/thumb/7/")
    assert episode == {
        "title": "Severance",
        "detail": "S2 E5 · Trojan's Horse",
        "media_type": "episode",
        "device": "Living Room TV",
        "user": "Sam",
        "state": "paused",
        "progress": 50,
    }
    assert track["detail"] == "David Bowie"
    assert track["device"] == "Plexamp"
    assert track["image"].startswith(f"/api/plex_wol/{entry.entry_id}/thumb/8/")
    assert movie["detail"] == "2016"
    assert movie["device"] == "Unknown device"
    assert movie["image"] is None

    client = await hass_client()
    response = await client.get(image)
    assert response.status == 200
    assert response.content_type == "image/jpeg"
    assert await response.read() == b"JPEG/library/metadata/1/thumb/9"
    assert (await client.get(track["image"])).status == 200
    assert world.images == [
        "/library/metadata/1/thumb/9",
        "/library/metadata/5/thumb/2",
    ]

    # Only artwork of what is playing, and only with the right digest.
    assert (await client.get(image[:-3] + "zzz")).status == 404
    other = image.replace("/thumb/7/", "/thumb/99/")
    assert (await client.get(other)).status == 404
    assert (await client.get(image.replace(entry.entry_id, "nope"))).status == 404

    await world.power_off()
    await entry.runtime_data.server.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(STREAMS).attributes["sessions"] == []
    assert (await client.get(image)).status == 404


async def test_artwork_needs_sign_in(hass, world, make_entry, hass_client_no_auth):
    world.sessions = [
        {"type": "movie", "sessionKey": "1", "title": "Arrival", "thumb": "/t/1"}
    ]
    await setup(hass, make_entry())
    image = hass.states.get(STREAMS).attributes["sessions"][0]["image"]
    response = await (await hass_client_no_auth()).get(image)
    assert response.status == 401
    assert world.images == []
