"""Liner notes: one sourced fact card per track, for the radio DJ to talk from.

  GET /health                               -> {"ok": true, "cards": N}
  GET /card?artist=..&title=..[&album=..]   -> the card (built on the spot if missing, within a few seconds)
  POST /rescan                              -> start a library pass now

Every night at 1am (and at start-up) it walks /music, reads each file's tags and builds a card for any
track that doesn't have one. Sources: MusicBrainz (credits, first release, label, samples), Wikipedia
(the artist's story, only when the page is clearly about a musician), and your own notes in
/data/notes/<Artist>.md, which always win. Every fact carries the URL it came from, so the DJ can stay
on facts. MusicBrainz asks for at most 1 request a second and a contact in the User-Agent; both are kept.
"""
import hashlib, json, os, re, threading, time, unicodedata
import urllib.parse, urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MUSIC = os.environ.get("MUSIC_DIR", "/music")
DATA = os.environ.get("DATA_DIR", "/data")
CARDS = os.path.join(DATA, "cards")
NOTES = os.path.join(DATA, "notes")
UA = f"HomeboxLinerNotes/1.0 ( {os.environ.get('CONTACT', 'hello@apxbuild.co.nz')} )"
AUDIO = (".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav", ".aac")
MUSICIAN = re.compile(r"\b(rapper|musician|singer|band|group|producer|DJ|duo|trio|composer|songwriter|"
                      r"hip[- ]hop|record label|album|EP|mixtape|emcee|MC)\b", re.I)
_mb_lock = threading.Lock()
_mb_last = [0.0]


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(.*?\)|\[.*?\]|feat\..*|ft\..*", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def key(artist, title):
    return hashlib.sha1(f"{norm(artist)}|{norm(title)}".encode()).hexdigest()[:20]


def get_json(url, mb=False, timeout=8):
    if mb:  # MusicBrainz: one request a second, shared across threads
        with _mb_lock:
            wait = 1.1 - (time.time() - _mb_last[0])
            if wait > 0:
                time.sleep(wait)
            _mb_last[0] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def musicbrainz(artist, title, album=None):
    q = f'recording:"{title}" AND artist:"{artist}"' + (f' AND release:"{album}"' if album else "")
    url = "https://musicbrainz.org/ws/2/recording?fmt=json&limit=5&query=" + urllib.parse.quote(q)
    hits = get_json(url, mb=True).get("recordings", [])
    hits = [h for h in hits if h.get("score", 0) >= 85 and norm(h.get("title")) == norm(title)]
    if not hits:
        return {}
    rec = hits[0]
    rid = rec["id"]
    full = get_json(f"https://musicbrainz.org/ws/2/recording/{rid}?fmt=json&inc=artist-credits+releases+labels+artist-rels+recording-rels+work-rels+tags", mb=True)
    src = f"https://musicbrainz.org/recording/{rid}"
    facts = []
    if full.get("first-release-date"):
        facts.append({"fact": f"First released {full['first-release-date']}", "source": src})
    rels = full.get("releases") or []
    if rels:
        rel = sorted(rels, key=lambda r: r.get("date") or "9999")[0]
        facts.append({"fact": f"Appears on the release \"{rel.get('title')}\"" + (f" ({rel.get('date')})" if rel.get("date") else ""), "source": src})
        for li in (rel.get("label-info") or [])[:1]:
            if li.get("label", {}).get("name"):
                facts.append({"fact": f"Label: {li['label']['name']}", "source": src})
    for r in full.get("relations") or []:
        t = r.get("type", "")
        who = (r.get("artist") or {}).get("name")
        if who and t in ("producer", "mix", "engineer", "instrument", "vocal", "programming"):
            role = t if t != "instrument" else "plays " + ", ".join(r.get("attributes") or ["instruments"])
            facts.append({"fact": f"{who}: {role}", "source": src})
        if t == "samples material" and r.get("recording"):
            s = r["recording"]
            by = ", ".join(c.get("name", "") for c in s.get("artist-credit") or []) or "another recording"
            facts.append({"fact": f"Samples \"{s.get('title')}\" by {by}", "source": src})
    tags = sorted(full.get("tags") or [], key=lambda t: -t.get("count", 0))[:4]
    if tags:
        facts.append({"fact": "Tagged: " + ", ".join(t["name"] for t in tags), "source": src})
    return {"musicbrainz_id": rid, "length_s": round((full.get("length") or 0) / 1000), "facts": facts}


def wikipedia(artist):
    s = get_json("https://en.wikipedia.org/w/rest.php/v1/search/page?limit=3&q=" + urllib.parse.quote(artist))
    for p in s.get("pages", []):
        if norm(p.get("title", "")).startswith(norm(artist)) and MUSICIAN.search(p.get("description") or p.get("excerpt") or ""):
            summ = get_json("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(p["key"]))
            text = (summ.get("extract") or "").strip()
            if text and MUSICIAN.search(text):
                url = (summ.get("content_urls") or {}).get("desktop", {}).get("page") or f"https://en.wikipedia.org/wiki/{p['key']}"
                return {"fact": text[:900], "source": url}
    return None


def own_notes(artist):
    for name in (artist, norm(artist)):
        path = os.path.join(NOTES, f"{name}.md")
        if os.path.exists(path):
            return {"fact": open(path, encoding="utf-8").read().strip()[:1500], "source": "your notes: " + os.path.basename(path)}
    return None


def build(artist, title, album=None):
    card = {"artist": artist, "title": title, "album": album, "built": datetime.now().isoformat(timespec="seconds"),
            "facts": [], "artist_story": None, "your_notes": None}
    try:
        card.update(musicbrainz(artist, title, album))
    except Exception as e:
        card["error_musicbrainz"] = str(e)[:200]
    try:
        card["artist_story"] = wikipedia(artist)
    except Exception as e:
        card["error_wikipedia"] = str(e)[:200]
    card["your_notes"] = own_notes(artist)
    return card


def save(card):
    os.makedirs(CARDS, exist_ok=True)
    path = os.path.join(CARDS, key(card["artist"], card["title"]) + ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def load(artist, title):
    path = os.path.join(CARDS, key(artist, title) + ".json")
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    return None


def tags_of(path):
    try:
        from mutagen import File
        f = File(path, easy=True)
        if not f or not f.tags:
            return None
        g = lambda k: (f.tags.get(k) or [None])[0]
        a, t = g("artist") or g("albumartist"), g("title")
        return (a, t, g("album")) if a and t else None
    except Exception:
        return None


def library_pass():
    done = 0
    for root, _, files in os.walk(MUSIC):
        for name in files:
            if not name.lower().endswith(AUDIO) or "/Shows" in root:
                continue
            t = tags_of(os.path.join(root, name))
            if not t or load(t[0], t[1]):
                continue
            save(build(*t))
            done += 1
    print(f"{datetime.now():%F %T} library pass: {done} new cards", flush=True)


def nightly():
    library_pass()
    while True:
        now = datetime.now()
        nxt = now.replace(hour=1, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt = datetime.fromtimestamp(nxt.timestamp() + 86400)
        time.sleep((nxt - now).total_seconds())
        library_pass()


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path == "/health":
            n = len(os.listdir(CARDS)) if os.path.isdir(CARDS) else 0
            return self._send(200, {"ok": True, "cards": n})
        if u.path == "/card":
            a, t = q.get("artist", "").strip(), q.get("title", "").strip()
            if not a or not t:
                return self._send(400, {"error": "artist and title are required"})
            card = load(a, t)
            if not card:
                card = build(a, t, q.get("album"))
                save(card)
            card["available"] = bool(card.get("facts") or card.get("artist_story") or card.get("your_notes"))
            return self._send(200, card)
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path.startswith("/rescan"):
            threading.Thread(target=library_pass, daemon=True).start()
            return self._send(202, {"ok": True})
        return self._send(404, {"error": "not found"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    os.makedirs(CARDS, exist_ok=True)
    os.makedirs(NOTES, exist_ok=True)
    threading.Thread(target=nightly, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8790"))), H).serve_forever()
