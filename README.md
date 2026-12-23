# Plex Wake-on-LAN for Home Assistant

[![Release](https://img.shields.io/github/v/release/digitui/ha-plex-wol)](https://github.com/digitui/ha-plex-wol/releases)
[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-support-orange)](https://buymeacoffee.com/digitui)

Keep your Plex server switched off, and wake it from Home Assistant when someone
wants to watch something.

<img src="https://raw.githubusercontent.com/digitui/ha-plex-wol/main/docs/images/card-playing.png" alt="The Plex Wake-on-LAN card in light and dark themes, listing what is playing on each device, with a Shut down button and an available update" width="800">

| Entity | What it does |
| --- | --- |
| `switch` Power | On sends Wake-on-LAN packets until Plex answers. Off shuts the server down, ready to be woken again. |
| `sensor` Status | Off, Waking up, On, On (Plex not responding), Shutting down, Updating |
| `sensor` Version | Installed Plex version. Remembered while the server is off. |
| `sensor` Active streams | Number of things playing. Its `sessions` attribute lists each one: title, device, person, playing or paused, progress, and the address of its poster. |
| `update` Plex Media Server | Shows new releases, even while the server is off, and installs them. If the server was off, it is woken first and shut down again afterwards. |

There is also a [dashboard card](#dashboard-card). By default, shutting down and
updating are refused while something is playing.

It runs alongside Home Assistant's own Plex integration. Keep that one if you use
its media player and library features.

**Supported servers:** Linux with systemd, with Plex installed from a `.deb` or
`.rpm` package ([Docker and others](#plex-in-docker-and-other-installs) need one
extra step). Windows and macOS servers get version reporting and updates through
Plex's own updater, and Windows can be woken, but neither can be shut down.

## 1. Install the integration

**Home Assistant 2026.11 or newer**

1. Go to **Settings > Marketplace** and choose **Add from link**.
2. Enter `https://github.com/digitui/ha-plex-wol`. Home Assistant may ask you to sign
   in to GitHub, which it needs for repositories added by link.
3. Download **Plex Wake-on-LAN**, then restart Home Assistant.

**Home Assistant 2026.3 to 2026.10:** in HACS, add the same address as a custom
repository of type *Integration*, download it and restart.

**By hand:** copy `custom_components/plex_wol` into the `custom_components` folder of
your Home Assistant configuration and restart.

## 2. Prepare the server

### Hardware

1. **Use a network cable.** Wake-on-LAN over Wi-Fi rarely works from a full shutdown.
2. **Switch on Wake-on-LAN in the BIOS/UEFI.** Look for *Wake on LAN*, *Power On by
   PCI-E* or *Resume by LAN*. Switch **off** *ErP*, *EuP* or *Deep Sleep*, which cut
   power to the network card.
3. **Give the server a fixed address**, for example with a DHCP reservation.
4. **Check the card.** `sudo ethtool eno1 | grep Wake` must show a `g` after
   *Supports Wake-on*. Replace `eno1` with the name after `dev` in the output of
   `ip route show default`.

### Install the helper

Plex on Linux cannot update itself, and nothing in Plex can switch the computer
off, so a small helper does both.

1. In Home Assistant, go to **Settings > Devices & services > Add integration >
   Plex Wake-on-LAN** and enter your server's address and
   [Plex token](https://support.plex.tv/articles/204059436). The next page shows a
   key made for this server. Leave it open.
2. On the server, download this repository and run the installer with that key:

   ```sh
   git clone https://github.com/digitui/ha-plex-wol.git
   cd ha-plex-wol/server/linux
   sudo ./install.sh --key "ssh-ed25519 AAAA... home-assistant-plex-wol"
   ```

   Without `git`, copy the `server/linux` folder to the server any other way.

   Add `--from 192.168.1.10`, with Home Assistant's address, to accept the key from
   there only. Add `--interface eno1` if the installer picks the wrong card.

3. Back in Home Assistant, continue. The address details are filled in for you.

The installer ends by showing what it found. `"wol_armed": true` means the server
is ready.

### What the installer changes

| Change | Why |
| --- | --- |
| Installs `ethtool`, `sudo`, `iproute2`, `python3` and the OpenSSH server if missing, and starts SSH | Needed by the helper |
| `/usr/local/sbin/plex-wol-helper` | The helper |
| Account `plexwol`, without a password | Home Assistant signs in as this |
| `/etc/sudoers.d/plex-wol` | Lets that account run the commands below as root, and nothing else |
| `plex-wol-arm.service` | Enables Wake-on-LAN at each start and again at each shutdown |
| `/etc/plex-wol` | Optional settings |

Read `install.sh` and `plex-wol-helper` before running them: they give Home
Assistant a limited form of root access.

`sudo ./install.sh --uninstall` removes all of it except the installed packages.

### Test it before relying on it

Turn the switch off in Home Assistant, wait until the fans stop, then turn it on.
Do this the first time while you can still reach the power button. The helper
checks that the network card accepted the Wake-on-LAN setting, but it cannot see
your BIOS/UEFI settings.

## Options

Under **Configure** on the integration: shut down or suspend, stream protection,
the public or Plex Pass update channel, and the time allowed for waking up.

Suspend wakes faster and uses slightly more power. Not every machine supports it.

## Dashboard card

The card comes with the integration. The dot on the Plex logo is grey when the server
is off, blue while it wakes, shuts down or updates, green when it is on, and orange
when the computer is on but Plex is not responding. Each stream shows its poster, or
the album cover for music. Shutting down takes a second tap.

<img src="https://raw.githubusercontent.com/digitui/ha-plex-wol/main/docs/images/card-states.png" alt="The card in five states, light and dark: off, waking up, on with an update available, Plex not responding, and asking to confirm a shutdown" width="800">

The pictures use sample titles and artwork. To add the card, edit a dashboard, choose **Add card**,
and search for *Plex Wake-on-LAN*. Refresh your browser if it is not listed. In YAML:

```yaml
type: custom:plex-wol-card
device: 0123456789abcdef   # pick the server in the visual editor to fill this in
name: Plex                 # optional
confirm_shutdown: true     # optional, asks for a second tap
show_playing: true         # optional, lists what is playing on which device
```

## Automations

Wake the server with the TV:

```yaml
triggers:
  - trigger: state
    entity_id: media_player.living_room_tv
    from: "off"
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.plex_power
```

Shut it down after 45 idle minutes:

```yaml
triggers:
  - trigger: state
    entity_id: sensor.plex_active_streams
    to: "0"
    for: "00:45:00"
actions:
  - action: switch.turn_off
    target:
      entity_id: switch.plex_power
```

Entity names follow your server's name. Only playback counts as activity: live TV
recordings, library scans and Plex's nightly maintenance do not. Leave the server
on at those times if you use them.

## Plex in Docker and other installs

If Plex did not come from a `.deb` or `.rpm` package, give the helper a script that
updates it. Create `/etc/plex-wol/update-hook`, for example:

```sh
#!/bin/sh
set -e
cd /opt/plex
docker compose pull plex
docker compose up -d plex
```

```sh
sudo chown root:root /etc/plex-wol/update-hook
sudo chmod 755 /etc/plex-wol/update-hook
```

It runs as root, with `public` or `plexpass` as its only argument. Container images
often appear some time after Plex publishes a release, so the update may stay listed
until the image is available.

## Windows servers

Turn off *Use the server helper* during setup and enter the MAC address yourself
(`ipconfig /all`, *Physical Address*). Then:

1. **Device Manager > Network adapters > your card > Properties > Power Management**:
   allow the device to wake the computer, with a magic packet only.
2. On the **Advanced** tab, enable *Wake on Magic Packet* and, if it is listed,
   *Shutdown Wake-On-Lan*.
3. **Control Panel > Power Options > Choose what the power buttons do**: untick
   *Turn on fast startup*. Many cards do not wake from it.

## Troubleshooting

| Problem | Try |
| --- | --- |
| Never wakes | Look at the network port: if its light is off while the server is off, the card has no power. Revisit the BIOS/UEFI. |
| Wakes from suspend but not from shutdown | ErP or Deep Sleep in the BIOS/UEFI |
| Wake-on-LAN keeps being switched off | If TLP is installed, set `WOL_DISABLE=N` in `/etc/tlp.conf`. |
| Never wakes, Home Assistant in Docker | The container needs `network_mode: host` to send broadcasts. |
| Never wakes, different VLAN | Routers do not forward broadcasts by default. Put both on one network or allow directed broadcasts. |
| The server refuses the key | Run the installer again with the key shown in Home Assistant. If `sshd_config` has `AllowUsers`, add `plexwol`. |
| SSH host key has changed | Expected after reinstalling the server. Use **Reconfigure** to trust the new key. Otherwise find out why first. |
| Status says Plex not responding | The computer is on but Plex is not: `systemctl status plexmediaserver`. |
| An update failed | The error is shown in Home Assistant. For more: `journalctl -u plex-wol-update`. If the server was woken for the update, it is left on. |

On the server, `sudo plex-wol-helper info` shows the current state and
`sudo plex-wol-helper arm` enables Wake-on-LAN.

## Security

- Home Assistant's key can run only these, and cannot open a shell or forward ports:
  `info`, `shutdown`, `suspend`, `update public`, `update plexpass`, `update-status`.
- Anyone who obtains that key can therefore shut your server down or update Plex,
  but not read files or run other programs. Use `--from` to restrict it further.
- Home Assistant remembers the server's SSH host key and refuses to connect if it
  changes.
- Updates are downloaded over HTTPS from plex.tv and checked against the checksum
  Plex publishes.
- The Plex token and the SSH key are stored in Home Assistant's configuration, and
  so in its backups. Diagnostics downloads leave both out.

## Development

```sh
pip install -r requirements_test.txt
pytest
```

To release a new version:

1. Raise `version` in `custom_components/plex_wol/manifest.json` and describe the
   changes under the same number at the top of `CHANGELOG.md`. The tests fail if the
   two differ.
2. Push to `main`, then run **Actions > Release > Run workflow** on GitHub. It repeats
   the checks, then publishes the tag and release.

The server helper has its own version, `VERSION` in `server/linux/plex-wol-helper`.
Raise it when the helper changes, and say in the changelog that the installer needs to
be run again.

## Support

If this keeps your server asleep and your power bill down, you can
[buy me a coffee](https://buymeacoffee.com/digitui). Thank you!

Not affiliated with Plex, Inc.
