"""The manifest and the changelog must agree before a release."""

import json
from pathlib import Path
import re

ROOT = Path(__file__).parent.parent


def test_version_matches_changelog():
    manifest = ROOT / "custom_components/plex_wol/manifest.json"
    version = json.loads(manifest.read_text())["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    newest = re.search(
        r"^## (\S+) - \d{4}-\d{2}-\d{2}$", (ROOT / "CHANGELOG.md").read_text(), re.M
    )
    assert newest and newest[1] == version
