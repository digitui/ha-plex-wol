# Changelog

Versions follow [Semantic Versioning](https://semver.org): the first number changes
when an update needs action from you, the second for new features, the third for fixes.

## 1.4.0 - 2026-12-24

- The card shows the poster, or the album cover for music, beside each stream. Home
  Assistant fetches the pictures from Plex, so the Plex token never reaches the
  browser, and only signed-in users can see them.
- The card's badge is now the Plex logo in its own gold, with a dot in the corner for
  the server's state. The logo greys out while the server is off.
- The Active streams sensor's `sessions` attribute has an `image` address for each
  stream.

## 1.3.0 - 2026-12-18

- Shows what is playing, on which device and for whom. The dashboard card lists each
  stream with a play or pause icon and its progress, and the Active streams sensor
  has a `sessions` attribute for automations. Hide the list on the card with
  `show_playing: false`.

## 1.2.2 - 2026-12-16

- The dashboard card and the power, status and version entities use Home Assistant's
  Plex icon. On the card, its color shows the state of the server.

## 1.2.1 - 2026-12-16

First public release. Tested against a simulated Plex server only, so try the first
shutdown while you can reach the server's power button.

- Wake a Plex server with Wake-on-LAN, and shut it down or suspend it ready to be
  woken again
- Plex version, server status and active streams; the version is remembered while the
  server is off
- Plex updates from Home Assistant, waking the server first if needed
- Dashboard card
- Helper and installer for Linux servers. Shutting down, and updating Plex on Linux,
  need it: see the [README](https://github.com/digitui/ha-plex-wol#2-prepare-the-server)
