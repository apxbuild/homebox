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
| Audiobooks, DIGS cuts, podcasts and e-books, with phone apps | `http://homebox:13378` | [advplyr/audiobookshelf](https://github.com/advplyr/audiobookshelf) |
| Speech to text (Whisper), OpenAI-compatible; `homebox transcribe` | `http://homebox:8000` | [speaches-ai/speaches](https://github.com/speaches-ai/speaches) |
| Song stem splitting; `homebox stems` | `media/stems/out` | [adefossez/demucs](https://github.com/adefossez/demucs) |
| Web page change alerts (NZQA, TEC, MoE, competitors) | `http://homebox:5000` | [dgtlmoon/changedetection.io](https://github.com/dgtlmoon/changedetection.io) |
| Automations and AI workflows | `http://homebox:5678` | [n8n-io/n8n](https://github.com/n8n-io/n8n) |
| AI players in Opawa Place (Kowhai, Tui, Weka); `homebox ai-players` | `http://homebox:8081` | [mindcraft-bots/mindcraft](https://github.com/mindcraft-bots/mindcraft), [ViaBackwards](https://github.com/ViaVersion/ViaBackwards) |
| Nightly encrypted offsite backup to Cloudflare R2 (`homebox-backup` bucket); `homebox offsite` | R2 | [restic/restic](https://github.com/restic/restic) |
| AI radio station: AI hosts, a 24/7 show grid, requests, live mic takeover, hourly station ID | `http://homebox:7700` | [perminder-klair/subwave](https://github.com/perminder-klair/subwave) |
| Spotify Connect speaker: pick "Homebox" in Spotify's device list and it plays through the box's speakers (Premium); `homebox spotify` | home network | [dtcooper/raspotify](https://github.com/dtcooper/raspotify) ([librespot](https://github.com/librespot-org/librespot)) |
| Music library with phone apps (the station plays from it) | `http://homebox:4533` | [navidrome/navidrome](https://github.com/navidrome/navidrome) |
| Liner notes: a sourced fact card per track (MusicBrainz, Wikipedia, your notes) so the DJ never makes things up | `http://homebox:8790` | this repo, `liner-notes/` |
| Podcast factory: recipes -> research -> script -> Kokoro voice -> cover -> RSS (BYPASS recipe included) | `http://homebox:8791` | this repo, `factory/` |
| Free unlimited web search for the factory, the DJ and Claude | `http://homebox:8888` | [searxng/searxng](https://github.com/searxng/searxng) |
| Private access from anywhere (phone, laptop) | Tailscale app | [tailscale/tailscale](https://github.com/tailscale/tailscale) |
| Nightly mirror of every apxbuild GitHub repo | `data/backups/github` | this repo, `scripts/backup-github.sh` |

The machine updates itself: Ubuntu security patches daily, and the containers every Sunday at 3am (`homebox update`).

## Install

**Hands-free (recommended).** Nothing to type after the first "yes".
1. Write **Ubuntu Server 24.04 LTS** to a USB stick with Rufus. If Rufus asks, choose **ISO image mode** (not DD).
2. Run [`usb/prepare-usb.ps1`](usb/prepare-usb.ps1) on Windows with the stick's drive letter:
   ```
   cd $env:USERPROFILE\Downloads
   irm https://raw.githubusercontent.com/apxbuild/homebox/main/usb/prepare-usb.ps1 -OutFile prepare-usb.ps1
   powershell -ExecutionPolicy Bypass -File .\prepare-usb.ps1 -Drive E
   ```
   It adds `autoinstall.yaml` and a `homebox` folder: your password (asked once), your SSH key, Opawa Place
   (`Downloads\opawa-place-server.zip`), optional music (`-Music D:\Music`) and `secrets.env`, which opens in Notepad
   for the keys you have (Tailscale auth key, Cloudflare tunnel, R2, AIMLAPI, GitHub, OpenRouter, Spotify name, your Minecraft name).
   Blank ones are fine. By hand instead: copy the files from [`usb/`](usb/) and see [`secrets.env.example`](usb/homebox/secrets.env.example).
3. Plug ethernet into the old PC, boot it from the stick (F12/F11/Esc at power-on) and answer **yes** to
   "Continue with autoinstall?". That is the only question, and it is there on purpose: it stops the stick wiping a PC
   it was left plugged into. **It wipes the PC's biggest disk.**
4. It installs Ubuntu, reboots, then installs the whole kit and sets itself up from the stick's files: joins Tailscale,
   connects the tunnel, imports Opawa Place and makes you admin, copies the music, names the Spotify speaker, starts the
   AI players, and switches on the backups. 20-45 minutes. Watch with `sudo tail -f /var/log/homebox-firstboot.log`.
   The settings are copied onto the box and deleted once used, so the stick can come out after the reboot.
   **Then reformat the stick**: it holds your password and keys in plain text.

No password file on the stick? The password is `homebox`, and it must be changed at the first sign-in.

**By hand.** Install Ubuntu Server with the defaults (username `cam`, OpenSSH ticked), then:

```
cd ~
curl -fsSL https://raw.githubusercontent.com/apxbuild/homebox/main/install.sh | bash
```

**Before it goes in the wardrobe:** in the BIOS, set **"Restore on AC power loss" to "Power On"**, so it comes back by itself after a power cut. Leave a few centimetres of air around it.

## The dashboard, on the screen and in Claude

- **Browser:** http://homebox (Homepage): every service, live stats, your sites, podcast feeds.
- **The PC's own screen:** plug in any monitor and it shows the live homebox dashboard (services up/down, CPU/RAM/disk,
  podcasts, backups), refreshing every 15 s. Sign in with Alt+F2. `homebox screen off` gives tty1 back to a login.
- **Terminal:** the same dashboard prints whenever you sign in (SSH or Alt+F2), or run `homebox dash`.
- **Claude (MCP):** `homebox mcp-key` shows the key and how to add it. Tools: `homebox_status`, `service_logs`,
  `restart_service`, `update_homebox`, `podcast_shows`, `podcast_test`, `podcast_run`, `web_search`, `song_notes`,
  `minecraft`. It reads Docker through a read-only proxy; restarts and updates are handed to the host's
  `homebox-mcp-actions` watcher, which only accepts "restart <homebox service>" and "update". No shell, no files.
  No webhooks needed: Claude calls in. For claude.ai and the phone, add a tunnel hostname (e.g. mcp.apxbuild.co.nz ->
  http://mcp:8765) and put `Authorization: Bearer <key>` under the connector's Request headers.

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

## Radio, liner notes and podcasts

- **Music:** copy albums into `media/music` (Artist/Album folders, tagged). Navidrome picks them up within 15 minutes; liner notes are researched overnight (1am).
- **Your own notes win:** put `data/liner-notes/notes/<Artist>.md` (e.g. from DIGS research) and the DJ uses those first.
- **Radio setup:** `homebox radio`, then open `http://homebox:7700/onboarding` and use the settings it prints (Navidrome, Remote voice at `http://kokoro:8080`, SearXNG). The Liner notes and Station ID segments are already installed.
- **Pod:** `patches/pod/` points Pod's voice and search at the box (free), with Cloudflare/Brave as backups. See its README.
- **Podcasts:** `homebox llm <key>` once, then `homebox podcast list`, `homebox podcast test bypass` (script only) and `homebox podcast run bypass`. Feeds: `http://homebox:8791/<show>/feed.xml`. `palmy-daily` is a hyper-local Palmerston North show (weather from Open-Meteo, council/RNZ/Manawatū Guardian pages, Eventfinda what's on, SearXNG news). New show: copy `factory/recipes/palmy-daily.yaml`. Source types: `feeds` (RSS), `pages` (any listing page; only new links, with each article's own description), `search` (SearXNG), `weather` (lat/lon).
- **BYPASS** runs here side by side with the live Cloudflare version (6am daily, its own feed) so you can compare before switching. Research and voice are free here; only the writing model is paid.

## Spotify Connect

The box is a Spotify speaker called **Homebox**: in Spotify on your phone or PC, tap the devices icon and pick it. It needs Spotify Premium, speakers plugged into the box (headphone jack, a USB sound dongle or an HDMI screen with speakers), and your phone on the home network (it doesn't show up over Tailscale).

```
cd ~
homebox spotify            # on or off, and its name
homebox spotify outputs    # the sound outputs it can see
homebox spotify output hw:1,0
homebox spotify name "Lounge"
homebox spotify off
```

It runs straight on Ubuntu, not in Docker, because it needs the sound card and home-network discovery (avahi). It updates itself with the daily Ubuntu updates. Raspotify is unofficial (librespot): fine for home, not for Snails or ITS.

## If the box dies

Everything important is in the R2 bucket `homebox-backup`, encrypted with the restic password (`homebox offsite-password`, which you saved somewhere else). On a new box: install the kit, then

```
cd /opt/stacks/homebox
export RESTIC_REPOSITORY=s3:https://<account-id>.r2.cloudflarestorage.com/homebox-backup RESTIC_PASSWORD=<saved password> AWS_ACCESS_KEY_ID=<id> AWS_SECRET_ACCESS_KEY=<secret>
sudo -E restic restore latest --target /
sudo tar -xzf data/minecraft-backups/<newest>.tgz -C data/minecraft   # newest nightly world backup
homebox update
```

## Safety

- Nothing is open to the internet. The router forwards no ports, the firewall only lets in your home network and your Tailscale devices, and Cloudflare reaches only the voice service, through the tunnel, with a key.
- Secrets live in `/opt/stacks/homebox/.env` on the box only, never in this repo.
- OpenClaw gets its own API key with a spending limit and its own chat account. It cannot see the rest of the box.
- Keep ITS data (student records, ITS keys) off this box. It is an Apxbuild machine.
