# Homebox

Cam's wardrobe server (Apxbuild): an old PC running Ubuntu Server, Docker and open-source tools, set up with one command.

| What | Where | Project |
|---|---|---|
| Dashboard: every service, machine stats, all your sites up or down | `http://homebox` | [gethomepage/homepage](https://github.com/gethomepage/homepage) |
| Manage stacks from a browser | `http://homebox:5001` | [louislam/dockge](https://github.com/louislam/dockge) |
| Site monitoring and phone alerts | `http://homebox:3001` | [louislam/uptime-kuma](https://github.com/louislam/uptime-kuma) |
| Machine stats | `http://homebox:61208` | [nicolargo/glances](https://github.com/nicolargo/glances) |
| Kokoro voice for DIGS Desk and the Pod (free here, paid on Cloudflare) | `http://homebox:8880` | [thewh1teagle/kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) |
| Opawa Place Minecraft (Paper), pauses when empty, nightly backups | `homebox:25565` | [itzg/docker-minecraft-server](https://github.com/itzg/docker-minecraft-server), [itzg/docker-mc-backup](https://github.com/itzg/docker-mc-backup) |
| OpenClaw agent, in its own container | `http://homebox:18789` | [openclaw/openclaw](https://github.com/openclaw/openclaw) |
| Cloudflare Tunnel, so Cloudflare can reach the voice with no router ports open | n/a | [cloudflare/cloudflared](https://github.com/cloudflare/cloudflared) |
| Claude Code, always on: drive it from the Claude app or claude.ai/code (Remote Control) | `homebox claude-install`, then `homebox claude on` | [Claude Code](https://code.claude.com/docs/en/remote-control) |
| Private access from anywhere (phone, laptop) | Tailscale app | [tailscale/tailscale](https://github.com/tailscale/tailscale) |
| Nightly mirror of every apxbuild GitHub repo | `data/backups/github` | this repo, `scripts/backup-github.sh` |

The machine updates itself: Ubuntu security patches daily, and the containers every Sunday at 3am (`homebox update`).

## Install

1. Write **Ubuntu Server 24.04 LTS** to a USB stick with Rufus. Boot the old PC from it and install with the defaults: username `cam`, **Install OpenSSH server** ticked, the whole disk.
2. Plug in the ethernet cable. Log in on the PC itself, or from Windows with `ssh cam@<the IP it shows>`, then run:

   ```
   cd ~
   curl -fsSL https://raw.githubusercontent.com/apxbuild/homebox/main/install.sh | bash
   ```

3. Follow the next steps it prints. Run `homebox help` at any time.

**Before it goes in the wardrobe:** in the BIOS, set **"Restore on AC power loss" to "Power On"**, so it comes back by itself after a power cut. Leave a few centimetres of air around it.

## Bring Opawa Place across

The server zip (`opawa-place-server.zip`: Paper 26.3, the LiDAR-built Opawa Place world) goes straight in. From the Windows PC (PowerShell):

```
cd C:\Users\CameronLock\Downloads
scp opawa-place-server.zip cam@homebox:~/
```

On the homebox:

```
cd ~
homebox mc-import ~/opawa-place-server.zip
```

A server folder works too (for example `C:\Users\User\OpawaServer` copied over with `scp -r`). Whatever was there before is kept in `data/minecraft-before-import-*`. Connect from Minecraft Java 26.3 to `homebox:25565`, then make yourself admin with `homebox mc op YourMinecraftName`.

## DIGS Desk voice

```
cd ~
homebox voice-key
```

Give DIGS Desk that key as the `KOKORO_KEY` secret, and the tunnel's public URL as `KOKORO_URL`. The desk uses this box first, then falls back to Workers AI, and no longer wakes the paid Cloudflare container.

## Safety

- Nothing is open to the internet. The router forwards no ports, the firewall only lets in your home network and your Tailscale devices, and Cloudflare reaches only the voice service, through the tunnel, with a key.
- Secrets live in `/opt/stacks/homebox/.env` on the box only, never in this repo.
- OpenClaw gets its own API key with a spending limit and its own chat account. It cannot see the rest of the box.
- Keep ITS data (student records, ITS keys) off this box. It is an Apxbuild machine.
