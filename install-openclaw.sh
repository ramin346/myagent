#!/bin/bash
set -euo pipefail
[[ $EUID == 0 && -d /run/systemd/system && -x /usr/bin/apt-get ]] || {
  echo "Run as root on Ubuntu or Debian with systemd."; exit 1; }
[[ -t 1 ]] || { echo "Use an interactive SSH session."; exit 1; }
apt-get update
apt-get install -y ca-certificates curl git dbus-user-session
if ! id clawbot >/dev/null 2>&1; then
  useradd -m -s /bin/bash clawbot
  touch /etc/clawbot-install-owner
fi
[[ -f /etc/clawbot-install-owner && $(id -u clawbot) != 0 ]] || {
  echo "Existing account. Stopping."; exit 1; }
loginctl enable-linger clawbot
uidnum=$(id -u clawbot)
systemctl start "user@$uidnum.service"
cd /home/clawbot
runuser -u clawbot -- env -i HOME=/home/clawbot USER=clawbot LOGNAME=clawbot \
  TERM="${TERM:-xterm}" LANG=C.UTF-8 XDG_RUNTIME_DIR="/run/user/$uidnum" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uidnum/bus" \
  PATH=/home/clawbot/.openclaw/bin:/usr/local/bin:/usr/bin:/bin bash -ec '
  umask 077
  if [[ ! -x "$HOME/.openclaw/bin/openclaw" ]]; then
    f=$(mktemp)
    curl -fsSL --proto "=https" --proto-redir "=https" --retry 3 https://openclaw.ai/install-cli.sh -o "$f"
    bash "$f" --no-onboard
    rm -f "$f"
  fi
  openclaw --version
  openclaw onboard --mode local --gateway-bind loopback --gateway-auth token --install-daemon
  openclaw gateway status --require-rpc
' </dev/tty
