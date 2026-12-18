#!/usr/bin/env bash
# Homebox installer for a fresh Ubuntu Server 24.04 LTS box. Safe to run again.
#   curl -fsSL https://raw.githubusercontent.com/apxbuild/homebox/main/install.sh | bash
set -euo pipefail

REPO=https://github.com/apxbuild/homebox.git
DIR=/opt/stacks/homebox
ME=${SUDO_USER:-$USER}
say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

[ "$(id -u)" -eq 0 ] && [ -z "${SUDO_USER:-}" ] && { echo "Run this as your normal user (cam), not root. It asks for sudo itself."; exit 1; }
. /etc/os-release
[ "${ID:-}" = ubuntu ] || { echo "This is for Ubuntu Server. Found: ${PRETTY_NAME:-unknown}"; exit 1; }
sudo -v

say "Updating Ubuntu and installing the basics"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get -y -qq upgrade
sudo DEBIAN_FRONTEND=noninteractive apt-get -y -qq install git curl jq ufw avahi-daemon unattended-upgrades ca-certificates openssl restic unzip tmux console-setup fonts-terminus-otb

say "Making it a server: name, time zone, never sleep, security updates on"
sudo hostnamectl set-hostname homebox
sudo timedatectl set-timezone Pacific/Auckland
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target >/dev/null
sudo sed -i 's/^#\?HandleLidSwitch=.*/HandleLidSwitch=ignore/' /etc/systemd/logind.conf || true
echo 'APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";' | sudo tee /etc/apt/apt.conf.d/20auto-upgrades >/dev/null

if ! command -v docker >/dev/null; then
  say "Installing Docker"
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo usermod -aG docker "$ME"
sudo mkdir -p /etc/docker
[ -f /etc/docker/daemon.json ] || echo '{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }' | sudo tee /etc/docker/daemon.json >/dev/null
sudo systemctl enable --now docker >/dev/null

say "Getting the homebox kit into $DIR"
sudo mkdir -p /opt/stacks
sudo chown "$ME":"$ME" /opt/stacks
if [ -d "$DIR/.git" ]; then git -c safe.directory="$DIR" -C "$DIR" pull --ff-only; else git clone -q "$REPO" "$DIR"; fi
cd "$DIR"
mkdir -p data/mcp/requests data/mcp/results data/minecraft data/minecraft-backups data/backups/github data/dockge data/uptime-kuma data/n8n \
  data/audiobookshelf/config data/audiobookshelf/metadata data/changedetection data/speaches data/demucs-cache \
  data/navidrome data/liner-notes data/factory media/audiobooks media/podcasts media/stems media/music/Shows
sudo restic self-update >/dev/null 2>&1 || true

if [ ! -f .env ]; then
  say "Writing settings (.env) with fresh secrets"
  cp .env.example .env
  RAM_GB=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo)
  if   [ "$RAM_GB" -ge 14 ]; then MC=4G
  elif [ "$RAM_GB" -ge 7 ];  then MC=3G
  else MC=2G; fi
  sed -i "s|^MC_MEMORY=.*|MC_MEMORY=$MC|" .env
fi
bash bin/homebox sync-env
# settings and media from the USB stick's homebox folder, if the box was installed from one
bash bin/homebox seed env || echo "Couldn't read the USB settings; carrying on."
chmod 600 .env
# when run by the first-boot service (as root), hand everything to the user
sudo chown -R "$ME":"$ME" "$DIR"
RAM_GB=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo)
[ "$RAM_GB" -ge 8 ] || echo "WARNING: only ${RAM_GB} GB of RAM. Everything will run, but slowly; 16 GB is comfortable."

say "Installing the 'homebox' command and the nightly/weekly jobs"
sudo /usr/bin/install -m 755 "$DIR/bin/homebox" /usr/local/bin/homebox
# lets the unattended Sunday update refresh this one command, and nothing else, without a password
echo "$ME ALL=(root) NOPASSWD: /usr/bin/install -m 755 $DIR/bin/homebox /usr/local/bin/homebox" | sudo tee /etc/sudoers.d/homebox >/dev/null
sudo chmod 440 /etc/sudoers.d/homebox
sudo visudo -cf /etc/sudoers.d/homebox >/dev/null
sudo cp systemd/*.service systemd/*.timer systemd/*.path /etc/systemd/system/
sudo sed -i "s|@USER@|$ME|g" /etc/systemd/system/homebox-update.service /etc/systemd/system/homebox-backup.service \
  /etc/systemd/system/homebox-mcp-actions.service /etc/systemd/system/homebox-screen.service
sudo systemctl daemon-reload
sudo systemctl enable --now homebox-update.timer homebox-backup.timer homebox-offsite.timer homebox-mcp-actions.path >/dev/null

say "The dashboard on the PC's own screen, and when you sign in"
sudo install -m 644 config/profile.d-homebox.sh /etc/profile.d/homebox.sh
# big, clear console font for whatever old monitor is plugged in
sudo sed -i 's/^FONTFACE=.*/FONTFACE="TerminusBold"/; s/^FONTSIZE=.*/FONTSIZE="12x24"/' /etc/default/console-setup 2>/dev/null && sudo setupcon --force 2>/dev/null || true
echo "Homebox - dashboard http://\4   (screen: Alt+F1, sign in: Alt+F2)" | sudo tee /etc/issue >/dev/null
sudo systemctl mask getty@tty1 >/dev/null 2>&1 || true
sudo systemctl enable homebox-screen >/dev/null

say "Firewall: only your home network and your Tailscale devices can reach it"
sudo ufw --force reset >/dev/null
sudo ufw default deny incoming >/dev/null
sudo ufw default allow outgoing >/dev/null
sudo ufw allow OpenSSH >/dev/null
for net in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do sudo ufw allow from "$net" >/dev/null; done
sudo ufw allow in on tailscale0 >/dev/null
sudo ufw --force enable >/dev/null

if ! command -v tailscale >/dev/null; then
  say "Installing Tailscale (private access from your phone, anywhere)"
  curl -fsSL https://tailscale.com/install.sh | sudo sh
fi

say "Spotify Connect: the box shows up as a speaker called Homebox (Spotify Premium)"
bash bin/homebox spotify on || echo "Spotify Connect didn't install yet; run 'homebox spotify on' later."

say "Building and starting everything (first time takes 10-30 minutes)"
sudo docker compose --env-file .env build --pull kokoro
sudo docker compose --env-file .env up -d --remove-orphans
sudo systemctl start homebox-screen || true

IP=$(hostname -I | awk '{print $1}')
NEXT="
  HOMEBOX is running.  Dashboard: http://$IP  (http://homebox once Tailscale is on)

  Next steps, one command each ('homebox help' lists everything):
    1. sudo tailscale up --ssh            sign in with the link, then install Tailscale on your phone
    2. homebox offsite <acct> <id> <key>  nightly encrypted backups to Cloudflare R2, then: homebox offsite-password
    3. homebox mc-import <zip|folder>     bring Opawa Place across
    4. homebox tunnel <token>             connect Cloudflare so DIGS Desk uses this voice server
    5. homebox claude-install             Claude Code on the box, driven from your phone
    6. homebox ai-players <key>           AI players in Opawa Place (OpenRouter key with a spend limit)
    7. homebox openclaw                   the OpenClaw agent
    8. homebox github <token>             nightly mirror of every apxbuild repo
    9. homebox mcp-key                    connect Claude to the box (claude.ai, phone, Claude Code)
"
echo "$NEXT" | sudo tee /etc/motd >/dev/null
say "Starting the AI radio station (SUB/WAVE)"
bash bin/homebox radio || echo "Radio didn't start yet; run 'homebox radio' later."
# first boot runs as root: hand the radio's own files (not the containers' state) back to the user
[ -d /opt/stacks/subwave ] && sudo find /opt/stacks/subwave -path /opt/stacks/subwave/state -prune -o -exec chown "$ME":"$ME" {} + \
  && sudo chown -R "$ME":"$ME" /opt/stacks/subwave/state/skills 2>/dev/null || true

say "Finishing the setup from the USB stick (keys, Tailscale, Opawa Place)"
bash bin/homebox seed finish || echo "Some USB setup steps didn't finish; see above."

say "Done."
echo "$NEXT"
echo "  Log out and back in once so 'docker' works without sudo."
