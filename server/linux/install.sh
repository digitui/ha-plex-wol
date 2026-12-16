#!/usr/bin/env bash
# Prepares a Linux Plex server for the Plex Wake-on-LAN integration.
# Safe to run again, for example after an update or to change the key.
set -euo pipefail
export PATH=$PATH:/usr/local/sbin:/usr/sbin:/sbin

readonly ACCOUNT=plexwol
readonly HOME_DIR=/var/lib/plexwol
readonly HELPER=/usr/local/sbin/plex-wol-helper
readonly UNIT=/etc/systemd/system/plex-wol-arm.service
readonly SUDOERS=/etc/sudoers.d/plex-wol
readonly CONFIG_DIR=/etc/plex-wol

usage() {
  cat <<EOF
Usage: sudo $0 --key "ssh-ed25519 AAAA..." [options]

  --key KEY          Public key shown by Home Assistant during setup (required)
  --from ADDRESS     Only accept that key from this address, e.g. 192.168.1.10
  --interface NAME   Network card to wake (default: the one with the default route)
  --uninstall        Remove everything this script installed
EOF
}

die() { echo "Error: $*" >&2; exit 1; }

key='' from='' interface='' uninstall=no
while (($#)); do
  case $1 in
    --key) key=${2:?--key needs a value}; shift 2 ;;
    --from) from=${2:?--from needs a value}; shift 2 ;;
    --interface) interface=${2:?--interface needs a value}; shift 2 ;;
    --uninstall) uninstall=yes; shift ;;
    -h | --help) usage; exit 0 ;;
    *) usage >&2; die "unknown option $1" ;;
  esac
done

((EUID == 0)) || die "run this with sudo"

if [[ $uninstall == yes ]]; then
  systemctl disable --now plex-wol-arm.service 2>/dev/null || true
  rm -f "$SUDOERS" "$UNIT" "$HELPER"
  rm -rf "$CONFIG_DIR"
  systemctl daemon-reload
  if id "$ACCOUNT" &>/dev/null; then
    userdel "$ACCOUNT"
    rm -rf "$HOME_DIR"
  fi
  echo "Removed. Packages such as openssh-server were left installed."
  exit 0
fi

# These end up in authorized_keys and config files, so be strict.
[[ $key =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9._@-]+)?$ ]] ||
  die "--key must be the single ssh-ed25519 line shown by Home Assistant"
[[ -z $from || $from =~ ^[0-9A-Fa-f.:/,]+$ ]] || die "--from must be an IP address or range"
if [[ -n $interface ]]; then
  [[ $interface =~ ^[A-Za-z0-9._@-]+$ && -e /sys/class/net/$interface ]] ||
    die "no network interface called $interface"
fi
[[ -d /run/systemd/system ]] || die "systemd is required"

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

missing=()
for tool in ethtool ip sudo sshd python3; do
  command -v "$tool" >/dev/null || missing+=("$tool")
done
if ((${#missing[@]})); then
  echo "Installing missing tools: ${missing[*]}"
  if command -v apt-get >/dev/null; then
    apt-get update -q
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
      ethtool iproute2 sudo openssh-server python3
  elif command -v dnf >/dev/null; then
    dnf install -y ethtool iproute sudo openssh-server python3
  else
    die "install these first: ${missing[*]}"
  fi
fi
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' ||
  die "Python 3.9 or newer is required"

echo "Installing the helper"
install -o root -g root -m 0755 "$here/plex-wol-helper" "$HELPER"
install -o root -g root -m 0644 "$here/plex-wol-arm.service" "$UNIT"
install -d -o root -g root -m 0755 "$CONFIG_DIR"
if [[ -n $interface ]]; then
  printf '{"interface": "%s"}\n' "$interface" >"$CONFIG_DIR/config.json"
fi

echo "Creating the restricted account $ACCOUNT"
if ! id "$ACCOUNT" &>/dev/null; then
  useradd --system --no-create-home --home-dir "$HOME_DIR" --shell /bin/sh "$ACCOUNT"
fi
# '*' means that no password matches, while key logins still work.
usermod -p '*' "$ACCOUNT"
options="restrict,command=\"$HELPER ssh\""
[[ -z $from ]] || options="from=\"$from\",$options"
# Owned by root, so the account cannot loosen its own restrictions.
install -d -o root -g root -m 0755 "$HOME_DIR" "$HOME_DIR/.ssh"
printf '%s %s\n' "$options" "$key" >"$HOME_DIR/.ssh/authorized_keys"
chmod 0644 "$HOME_DIR/.ssh/authorized_keys"
if command -v restorecon >/dev/null; then
  if command -v semanage >/dev/null; then
    semanage fcontext -a -t ssh_home_t "$HOME_DIR/\.ssh(/.*)?" 2>/dev/null || true
  fi
  restorecon -R "$HOME_DIR" || true
fi

# One sudo rule per verb, taken from the helper so the two cannot disagree.
rules=$(mktemp)
trap 'rm -f "$rules"' EXIT
"$HELPER" verbs | sed "s|^|$ACCOUNT ALL=(root) NOPASSWD: $HELPER |" >"$rules"
visudo -c -q -f "$rules" || die "the generated sudo rules are not valid"
install -o root -g root -m 0440 "$rules" "$SUDOERS"

echo "Starting services"
systemctl daemon-reload
systemctl enable --now ssh.service 2>/dev/null ||
  systemctl enable --now sshd.service 2>/dev/null ||
  echo "Warning: could not start the SSH service; start it yourself"
if sshd -T 2>/dev/null | grep -Eqi '^allow(users|groups) '; then
  echo "Warning: sshd_config limits who may log in; add $ACCOUNT to AllowUsers or AllowGroups"
fi
systemctl enable plex-wol-arm.service
if ! systemctl restart plex-wol-arm.service; then
  echo
  echo "Wake-on-LAN could NOT be armed:"
  "$HELPER" arm || true
  echo "The helper refuses to shut the server down until this is fixed."
fi

echo
"$HELPER" info | /usr/bin/python3 -m json.tool ||
  echo "Warning: the helper reported a problem, shown above"
echo
echo "Done. Return to Home Assistant and continue with user name '$ACCOUNT'."
