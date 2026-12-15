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
sudo DEBIAN_FRONTEND=noninteractive apt-get -y -qq install git curl jq ufw avahi-daemon unattended-upgrades ca-certificates openssl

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
if [ -d "$DIR/.git" ]; then git -C "$DIR" pull --ff-only; else git clone -q "$REPO" "$DIR"; fi
cd "$DIR"
mkdir -p data/minecraft data/minecraft-backups data/backups/github data/dockge data/uptime-kuma

if [ ! -f .env ]; then
  say "Writing settings (.env) with fresh secrets"
  cp .env.example .env
  RAM_GB=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo)
  if   [ "$RAM_GB" -ge 14 ]; then MC=4G
  elif [ "$RAM_GB" -ge 7 ];  then MC=3G
  else MC=2G; fi
  sed -i "s|^KOKORO_KEY=.*|KOKORO_KEY=$(openssl rand -hex 24)|; s|^RCON_PASSWORD=.*|RCON_PASSWORD=$(openssl rand -hex 16)|; s|^MC_MEMORY=.*|MC_MEMORY=$MC|" .env
  chmod 600 .env
fi

say "Installing the 'homebox' command and the nightly/weekly jobs"
sudo /usr/bin/install -m 755 "$DIR/bin/homebox" /usr/local/bin/homebox
# lets the unattended Sunday update refresh this one command, and nothing else, without a password
echo "$ME ALL=(root) NOPASSWD: /usr/bin/install -m 755 $DIR/bin/homebox /usr/local/bin/homebox" | sudo tee /etc/sudoers.d/homebox >/dev/null
sudo chmod 440 /etc/sudoers.d/homebox
sudo visudo -cf /etc/sudoers.d/homebox >/dev/null
sudo cp systemd/*.service systemd/*.timer /etc/systemd/system/
sudo sed -i "s|@USER@|$ME|g" /etc/systemd/system/homebox-update.service /etc/systemd/system/homebox-backup.service
sudo systemctl daemon-reload
sudo systemctl enable --now homebox-update.timer homebox-backup.timer >/dev/null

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

say "Building the voice server and starting everything (first time takes 5-15 minutes)"
sudo docker compose --env-file .env build --pull kokoro
sudo docker compose --env-file .env up -d --remove-orphans

IP=$(hostname -I | awk '{print $1}')
say "Done. Homebox is running."
cat <<EOF

  Dashboard:     http://$IP          (or http://homebox.local on your home Wi-Fi)
  Stacks:        http://$IP:5001     (Dockge: make an admin login the first time)
  Site alerts:   http://$IP:3001     (Uptime Kuma: make an admin login the first time)
  Minecraft:     $IP:25565

  Next steps (each is one command; run 'homebox help' any time):
    1. sudo tailscale up --ssh       sign in with the link it prints, then install Tailscale on your phone
    2. homebox tunnel <token>        connect Cloudflare so DIGS Desk uses this voice server
    3. homebox mc-import <folder>    bring Opawa Place across from the Windows PC
    4. homebox openclaw              set up the OpenClaw agent (asks for its own API key)
    5. homebox github <token>        nightly backups of every apxbuild repo
    6. homebox claude-install        Claude Code on the box, driven from your phone (Remote Control)

  Log out and back in once so 'docker' works without sudo.
EOF
