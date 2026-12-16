"""Tests for the helper that runs on the Linux server."""

import hashlib
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import io
import json
from pathlib import Path

import pytest

from .conftest import NEW, OLD

PATH = Path(__file__).parent.parent / "server/linux/plex-wol-helper"
PACKAGE = b"package contents"


@pytest.fixture
def helper(monkeypatch, tmp_path):
    """Load the script with every command it runs recorded instead."""
    loader = SourceFileLoader("plex_wol_helper", str(PATH))
    module = module_from_spec(spec_from_loader("plex_wol_helper", loader))
    loader.exec_module(module)
    module.commands = []
    module.supported = "pumbg"
    module.accepts = True
    module.active = "d"

    def run(*args, **kwargs):
        module.commands.append(args)
        if args[0] == "ethtool" and args[1] == "-s" and module.accepts:
            module.active = "g"
        elif args[0] == "ethtool":
            return (
                f"\tSupports Wake-on: {module.supported}\n\tWake-on: {module.active}\n"
            )
        return ""

    monkeypatch.setattr(module, "run", run)
    monkeypatch.setattr(module, "STATE", tmp_path / "state/update.json")
    monkeypatch.setattr(module, "find_interface", lambda: ("br0", "eno1"))
    monkeypatch.setattr(module, "package_manager_busy", lambda: False)
    monkeypatch.setattr(module, "installed_version", lambda method: OLD)
    monkeypatch.setattr(module.platform, "machine", lambda: "x86_64")
    return module


def publish(helper, monkeypatch, **changes):
    release = {
        "build": "linux-x86_64",
        "distro": "debian",
        "url": "https://downloads.plex.tv/plex.deb",
        "checksum": hashlib.sha1(PACKAGE).hexdigest(),
    } | changes
    feed = {"computer": {"Linux": {"version": NEW, "releases": [release]}}}

    def fetch(url, token=None):
        return io.BytesIO(
            PACKAGE if url == release["url"] else json.dumps(feed).encode()
        )

    monkeypatch.setattr(helper, "fetch", fetch)


def powered_off(helper):
    return any(command[0] == "systemd-run" for command in helper.commands)


def test_power_off_arms_first(helper):
    helper.power("poweroff")
    assert (
        helper.commands.index(("ethtool", "-s", "eno1", "wol", "g"))
        < len(helper.commands) - 1
    )
    assert helper.commands[-1][-2:] == ("systemctl", "poweroff")


@pytest.mark.parametrize(("supported", "accepts"), [("d", True), ("g", False)])
def test_stays_on_if_it_could_not_be_woken(helper, supported, accepts):
    helper.supported, helper.accepts = supported, accepts
    with pytest.raises(helper.Problem, match="Wake-on-LAN"):
        helper.power("poweroff")
    assert not powered_off(helper)


@pytest.mark.parametrize("busy", ["update_running", "package_manager_busy"])
def test_stays_on_while_installing(helper, monkeypatch, busy):
    monkeypatch.setattr(helper, busy, lambda: True)
    with pytest.raises(helper.Problem):
        helper.power("poweroff")
    assert not powered_off(helper)


@pytest.mark.parametrize(
    "command", ["", "id", "info; id", "info\nid", "arm", "do-update public", "update x"]
)
def test_ssh_allows_only_known_verbs(helper, monkeypatch, command):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", command)
    monkeypatch.setattr(helper.os, "execv", lambda *args: pytest.fail("ran"))
    with pytest.raises(helper.Problem, match="Not allowed"):
        helper.main(["ssh"])


def test_installs_package(helper, monkeypatch):
    publish(helper, monkeypatch)
    assert helper.install_package("deb", "public") is True
    assert any(command[0] == "apt-get" for command in helper.commands)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"checksum": "0" * 40}, "checksum"),
        ({"url": "https://example.com/plex.deb"}, "location"),
        ({"build": "linux-aarch64"}, "no debian package"),
    ],
)
def test_rejects_bad_package(helper, monkeypatch, changes, message):
    publish(helper, monkeypatch, **changes)
    with pytest.raises(helper.Problem, match=message):
        helper.install_package("deb", "public")
    assert not any(command[0] == "apt-get" for command in helper.commands)


def test_never_downgrades(helper, monkeypatch):
    publish(helper, monkeypatch)
    monkeypatch.setattr(helper, "installed_version", lambda method: "9.0.0.1-x")
    assert helper.install_package("deb", "public") is False


def test_reports_interrupted_update(helper):
    helper.save_state("running")
    assert helper.update_status()["state"] == "failed"
