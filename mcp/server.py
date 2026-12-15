# Homebox MCP: lets Claude (claude.ai, the phone app, Claude Code) check and drive the wardrobe server.
#   URL:  https://<your tunnel hostname>/mcp          Header:  Authorization: Bearer <MCP_KEY>   (homebox mcp-key)
# It can look at everything, but can only *do* a short list of safe things: restart a homebox service, run the weekly
# update, make podcasts, search the web, look up a song, and send Minecraft commands. No shell, no file access.
import json, os, socket, struct, time, uuid

import requests
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

KEY = os.environ.get("MCP_KEY", "")
DOCKER = os.environ.get("DOCKER_HOST", "http://docker-proxy:2375").replace("tcp://", "http://")
FACTORY = os.environ.get("FACTORY_URL", "http://factory:8791")
SEARX = os.environ.get("SEARXNG_URL", "http://searxng:8080")
NOTES = os.environ.get("LINER_NOTES_URL", "http://liner-notes:8790")
GLANCES = os.environ.get("GLANCES_URL", "http://glances:61208")
DATA = os.environ.get("DATA_DIR", "/data")

mcp = FastMCP(
    "homebox",
    instructions="Cam's wardrobe home server (Apxbuild). Start with homebox_status. Restarts and updates are queued "
                 "to the box and take up to a minute; podcast runs take a few minutes, so check podcast_shows after.",
    host="0.0.0.0", port=8765, stateless_http=True, json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),  # the bearer key guards it
)


def _get(url, **kw):
    r = requests.get(url, timeout=kw.pop("timeout", 15), **kw)
    r.raise_for_status()
    return r


def _containers():
    return _get(f"{DOCKER}/containers/json", params={"all": "true"}).json()


def _stats():
    out = {}
    try:
        q = _get(f"{GLANCES}/api/4/quicklook", timeout=5).json()
        out.update({"cpu_percent": q.get("cpu"), "ram_percent": q.get("mem"), "cpu_name": q.get("cpu_name")})
        fs = [f for f in _get(f"{GLANCES}/api/4/fs", timeout=5).json() if f.get("mnt_point") in ("/", "/etc/os-release")]
        if fs:
            out["disk_percent"] = fs[0].get("percent")
            out["disk_free_gb"] = round(fs[0].get("free", 0) / 1e9, 1)
        out["uptime"] = _get(f"{GLANCES}/api/4/uptime", timeout=5).json()
    except Exception as e:
        out["stats_error"] = str(e)[:120]
    return out


@mcp.tool()
def homebox_status() -> dict:
    """Everything at a glance: every service (running or not), CPU/RAM/disk, the Cloudflare tunnel, and podcast shows."""
    cs = _containers()
    services = sorted(({"name": c["Names"][0].lstrip("/"), "state": c["State"], "status": c["Status"]} for c in cs),
                      key=lambda s: (s["state"] == "running", s["name"]))
    down = [s["name"] for s in services if s["state"] != "running"]
    try:
        shows = _get(f"{FACTORY}/api/status").json()
    except Exception as e:
        shows = {"error": str(e)[:120]}
    return {"summary": f"{len(services) - len(down)} of {len(services)} services running" + (f"; down: {', '.join(down)}" if down else ""),
            "machine": _stats(), "tunnel": next((s["status"] for s in services if s["name"] == "cloudflared"), "not set up"),
            "services": services, "podcasts": shows}


def _demux(raw):
    """Docker's log stream has an 8-byte header per chunk when the container has no TTY."""
    out, i = [], 0
    while i + 8 <= len(raw) and raw[i] in (0, 1, 2):
        n = struct.unpack(">I", raw[i + 4:i + 8])[0]
        out.append(raw[i + 8:i + 8 + n]); i += 8 + n
    return (b"".join(out) if out else raw).decode("utf-8", "replace")


@mcp.tool()
def service_logs(service: str, lines: int = 80) -> str:
    """The last lines of one service's log (e.g. kokoro, factory, minecraft, cloudflared, searxng)."""
    names = {c["Names"][0].lstrip("/") for c in _containers()}
    if service not in names:
        return f"No service called {service}. Services: {', '.join(sorted(names))}"
    r = _get(f"{DOCKER}/containers/{service}/logs", params={"stdout": 1, "stderr": 1, "timestamps": 1, "tail": max(1, min(lines, 400))})
    return _demux(r.content)[-20000:]


def _queue(action, arg=""):
    """Ask the box itself to do something (a systemd watcher on the host runs only restart/update, then answers)."""
    rid = uuid.uuid4().hex[:12]
    q, res = os.path.join(DATA, "requests"), os.path.join(DATA, "results")
    os.makedirs(q, exist_ok=True)
    tmp = os.path.join(q, rid + ".tmp")
    open(tmp, "w").write(f"{action} {arg}\n")
    os.rename(tmp, os.path.join(q, rid + ".req"))
    path = os.path.join(res, rid + ".txt")
    for _ in range(170):
        if os.path.exists(path):
            out = open(path).read(); os.remove(path)
            return out.strip() or "Done."
        time.sleep(1)
    return "Queued; still going after 3 minutes. Check homebox_status shortly."


@mcp.tool()
def restart_service(service: str) -> str:
    """Restart one homebox service (only services in the homebox kit can be restarted)."""
    return _queue("restart", service)


@mcp.tool()
def update_homebox() -> str:
    """Run the weekly update now: pull the kit from GitHub, new images, restart what changed."""
    return _queue("update")


@mcp.tool()
def podcast_shows() -> dict:
    """The podcast factory's shows: next run, last result, private feed URL."""
    return _get(f"{FACTORY}/api/status").json()


def _factory_post(path, timeout):
    r = requests.post(f"{FACTORY}{path}", headers={"Authorization": f"Bearer {KEY}"}, timeout=timeout)
    try:
        return r.json()
    except ValueError:
        return {"error": r.text[:300]}


@mcp.tool()
def podcast_test(show: str) -> dict:
    """Research and write today's script for a show, without voicing or publishing it (about a minute)."""
    return _factory_post(f"/api/run/{show}?test=1", 280)


@mcp.tool()
def podcast_run(show: str) -> dict:
    """Make and publish a full episode of a show now (to its feed on the box). Takes a few minutes."""
    return _factory_post(f"/api/run/{show}", 30)


@mcp.tool()
def web_search(query: str, news: bool = False, days: int = 0) -> list:
    """Search the web through the box's own SearXNG (free, private). news=True for news; days limits to recent results."""
    params = {"q": query, "format": "json", "categories": "news" if news else "general"}
    if days:
        params["time_range"] = "day" if days <= 1 else "week" if days <= 7 else "month" if days <= 31 else "year"
    res = _get(f"{SEARX}/search", params=params, timeout=25).json().get("results", [])[:12]
    return [{"title": x.get("title"), "url": x.get("url"), "snippet": x.get("content"), "published": x.get("publishedDate")} for x in res]


@mcp.tool()
def song_notes(artist: str, title: str) -> dict:
    """Facts about a song from the radio's liner-notes service (MusicBrainz credits, Wikipedia, Cam's own notes)."""
    return _get(f"{NOTES}/card", params={"artist": artist, "title": title}, timeout=40).json()


BLOCKED_MC = {"stop", "op", "deop", "ban-ip", "pardon-ip", "save-off"}


def _rcon(cmd):
    host, port, pw = os.environ.get("RCON_HOST", "minecraft"), 25575, os.environ.get("RCON_PASSWORD", "")
    def pkt(rid, kind, body):
        b = body.encode() + b"\x00\x00"
        return struct.pack("<iii", len(b) + 8, rid, kind) + b
    def read(s):
        n = struct.unpack("<i", s.recv(4))[0]
        data = b""
        while len(data) < n:
            data += s.recv(n - len(data))
        rid, _ = struct.unpack("<ii", data[:8])
        return rid, data[8:-2].decode("utf-8", "replace")
    with socket.create_connection((host, port), timeout=6) as s:
        s.sendall(pkt(1, 3, pw))
        if read(s)[0] == -1:
            raise RuntimeError("RCON password refused")
        s.sendall(pkt(2, 2, cmd))
        return read(s)[1]


@mcp.tool()
def minecraft(command: str) -> str:
    """Run a Minecraft server command on Opawa Place (e.g. 'list', 'say hi', 'time set day', 'weather clear')."""
    word = command.strip().lstrip("/").split(" ")[0].lower()
    if word in BLOCKED_MC:
        return f"'{word}' isn't allowed from here; do it on the box."
    try:
        return _rcon(command.strip().lstrip("/")) or "(done, no reply)"
    except (socket.timeout, ConnectionRefusedError, OSError) as e:
        return f"The server isn't answering ({e}). It pauses itself when nobody is on and wakes when a player joins."


class BearerGate:
    """Every request needs Authorization: Bearer <MCP_KEY>, except /health."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            if scope["path"] == "/health":
                body = b'{"ok":true}'
                await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
                return await send({"type": "http.response.body", "body": body})
            auth = dict(scope.get("headers") or []).get(b"authorization", b"").decode()
            if not KEY or auth != f"Bearer {KEY}":
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
                return await send({"type": "http.response.body", "body": json.dumps({"error": "locked"}).encode()})
        await self.app(scope, receive, send)


if __name__ == "__main__":
    uvicorn.run(BearerGate(mcp.streamable_http_app()), host="0.0.0.0", port=8765, log_level="warning")
