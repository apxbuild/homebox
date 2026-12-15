"""Homebox podcast factory: one YAML recipe per show -> researched, written, voiced, covered and published episodes.

  python factory.py list            shows and when each runs next
  python factory.py test <slug>     research + script only, printed (no voice, nothing published)
  python factory.py run <slug>      make an episode now
  python factory.py serve           the scheduler + feed server on :8791 (what the container runs)

Pipeline per episode:
  1. gather   RSS/Atom feeds and SearXNG news searches (free), deduped and kept fresh
  2. write    the recipe's stages in order (e.g. analyst memo -> host script) through any OpenAI-compatible LLM
  3. voice    Kokoro on the box (free), sentence by sentence with natural pauses
  4. master   ffmpeg: optional intro/outro, loudness to -16 LUFS, tags
  5. cover    a branded template cover (free; no AI image bill)
  6. publish  MP3 + cover + sources JSON + RSS feed under /podcasts/<slug>; optional copy to Cloudflare R2
  7. air      a tagged copy in /shows/<Show> so Navidrome and the radio station can schedule it
"""
import html, json, os, re, shutil, subprocess, sys, tempfile, threading, time, traceback
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from xml.sax.saxutils import escape

import feedparser, requests, yaml
from croniter import croniter

RECIPES = os.environ.get("RECIPES_DIR", "/recipes")
PODCASTS = os.environ.get("PODCASTS_DIR", "/podcasts")
SHOWS = os.environ.get("SHOWS_DIR", "/shows")
DATA = os.environ.get("DATA_DIR", "/data")
FEED_BASE = os.environ.get("FEED_BASE_URL", "http://homebox:8791").rstrip("/")
LLM_BASE = os.environ.get("LLM_BASE_URL", "https://api.aimlapi.com/v1").rstrip("/")
LLM_KEY = os.environ.get("LLM_API_KEY", "")
KOKORO = os.environ.get("KOKORO_URL", "http://kokoro:8080").rstrip("/")
KOKORO_KEY = os.environ.get("KOKORO_KEY", "")
SEARXNG = os.environ.get("SEARXNG_URL", "http://searxng:8080").rstrip("/")
UA = {"User-Agent": "HomeboxPodcastFactory/1.0 (+hello@apxbuild.co.nz)"}
_running = set()


def log(slug, msg):
    line = f"{datetime.now():%F %T} [{slug}] {msg}"
    print(line, flush=True)
    os.makedirs(os.path.join(DATA, "logs"), exist_ok=True)
    with open(os.path.join(DATA, "logs", f"{slug}.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def recipes():
    out = {}
    for name in sorted(os.listdir(RECIPES)):
        if name.endswith((".yaml", ".yml")) and not name.startswith("_"):
            r = yaml.safe_load(open(os.path.join(RECIPES, name), encoding="utf-8"))
            r.setdefault("slug", os.path.splitext(name)[0])
            out[r["slug"]] = r
    return out


# ---------- 1. gather ----------
def clean(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", text).strip()


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()[:80]


def gather(r):
    src = (r.get("sources") or {})
    max_age = timedelta(hours=float(src.get("max_age_hours", 36)))
    now = datetime.now(timezone.utc)
    items, seen = [], set()

    def add(title, summary, url, source, when):
        k = norm_title(title)
        if not title or k in seen:
            return
        if when and now - when > max_age:
            return
        seen.add(k)
        items.append({"title": clean(title), "summary": clean(summary)[:500], "url": url, "source": source,
                      "published": when.isoformat(timespec="minutes") if when else None})

    for feed in src.get("feeds", []):
        url = feed["url"] if isinstance(feed, dict) else feed
        must = [w.lower() for w in (feed.get("keywords", []) if isinstance(feed, dict) else [])]
        try:
            resp = requests.get(url, headers=UA, timeout=20)
            parsed = feedparser.parse(resp.content)
            name = clean(parsed.feed.get("title")) or url
            for e in parsed.entries[: src.get("per_feed", 25)]:
                text = f"{e.get('title', '')} {e.get('summary', '')}".lower()
                if must and not any(w in text for w in must):
                    continue
                t = e.get("published_parsed") or e.get("updated_parsed")
                when = datetime(*t[:6], tzinfo=timezone.utc) if t else None
                add(e.get("title"), e.get("summary"), e.get("link"), name, when)
        except Exception as ex:
            log(r["slug"], f"feed failed {url}: {ex}")

    for page in src.get("pages", []):
        for it in scrape_page(r["slug"], page):
            add(it["title"], it["summary"], it["url"], it["source"], None)

    if src.get("weather"):
        try:
            w = weather(src["weather"])
            items.append(w); seen.add(norm_title(w["title"]))
        except Exception as ex:
            log(r["slug"], f"weather failed: {ex}")

    for s in src.get("search", []):
        q = s["q"] if isinstance(s, dict) else s
        params = {"q": q, "format": "json", "categories": "news", "language": "en",
                  "time_range": (s.get("time_range", "day") if isinstance(s, dict) else "day")}
        try:
            res = requests.get(f"{SEARXNG}/search", params=params, headers=UA, timeout=25).json()
            for h in res.get("results", [])[: src.get("per_search", 10)]:
                when = None
                if h.get("publishedDate"):
                    try:
                        when = datetime.fromisoformat(h["publishedDate"].replace("Z", "+00:00"))
                        if when.tzinfo is None:
                            when = when.replace(tzinfo=timezone.utc)
                    except ValueError:
                        pass
                add(h.get("title"), h.get("content"), h.get("url"), h.get("engine") or "search", when)
        except Exception as ex:
            log(r["slug"], f"search failed '{q}': {ex}")

    items.sort(key=lambda i: i["published"] or "", reverse=True)
    return items[: src.get("max_items", 30)]


class _Links(__import__("html.parser").parser.HTMLParser):
    """Collects (href, text) for every link on a page, plus the page's meta description."""
    def __init__(self):
        super().__init__(); self.links, self._href, self._text, self.desc = [], None, [], ""
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self._href, self._text = a["href"], []
        if tag == "meta" and (a.get("name") == "description" or a.get("property") == "og:description"):
            self.desc = self.desc or a.get("content", "")
    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)
    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, re.sub(r"\s+", " ", "".join(self._text)).strip()))
            self._href = None


def scrape_page(slug, page):
    """Headlines from any listing page (council news, event guides, local news topics), new ones first.
    page: {url, name, match: regex the link must contain, min_chars: 20, max: 12, describe: 6}"""
    from urllib.parse import urljoin
    url, name = page["url"], page.get("name") or page["url"]
    seen_path = os.path.join(DATA, "seen", f"{slug}.json")
    os.makedirs(os.path.dirname(seen_path), exist_ok=True)
    first = not os.path.exists(seen_path)
    seen = set() if first else set(json.load(open(seen_path)))
    try:
        p = _Links(); p.feed(requests.get(url, headers=UA, timeout=25).text)
    except Exception as ex:
        log(slug, f"page failed {url}: {ex}")
        return []
    pat = re.compile(page["match"]) if page.get("match") else None
    out, dup = [], set()
    for href, text in p.links:
        full = urljoin(url, href).split("#")[0]
        if len(text) < int(page.get("min_chars", 20)) or full in dup or (pat and not pat.search(full)):
            continue
        dup.add(full)
        out.append({"title": text, "summary": "", "url": full, "source": name, "new": full not in seen})
    out.sort(key=lambda i: not i["new"])  # unseen first
    # first ever run: a listing page's links have no dates, so take only the top few (newest on most sites)
    out = out[: 3 if first else int(page.get("max", 12))]
    for it in out[: int(page.get("describe", 6))]:  # a line of context from each article's own description
        try:
            d = _Links(); d.feed(requests.get(it["url"], headers=UA, timeout=15).text[:200000]); it["summary"] = d.desc
        except Exception:
            pass
    json.dump(sorted(seen | {i["url"] for i in out})[-2000:], open(seen_path, "w"))
    return [i for i in out if i["new"]] or out[:3]


WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle",
       55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow",
       80: "showers", 81: "heavy showers", 82: "violent showers", 95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


def weather(cfg):
    """Today's forecast from Open-Meteo (free, no key; data CC BY 4.0)."""
    q = {"latitude": cfg["lat"], "longitude": cfg["lon"], "timezone": "Pacific/Auckland", "forecast_days": 2,
         "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max,sunrise,sunset,uv_index_max"}
    d = requests.get(os.environ.get("OPENMETEO_URL", "https://api.open-meteo.com/v1/forecast"), params=q, headers=UA, timeout=20).json()["daily"]
    day = lambda i: (f"{WMO.get(d['weather_code'][i], 'mixed')}, high {round(d['temperature_2m_max'][i])} and low {round(d['temperature_2m_min'][i])} degrees, "
                     f"{d['precipitation_probability_max'][i]} percent chance of rain, winds to {round(d['wind_speed_10m_max'][i])} km/h gusting {round(d['wind_gusts_10m_max'][i])}")
    place = cfg.get("place", "here")
    return {"title": f"Weather for {place} today", "summary": f"Today: {day(0)}; UV index up to {round(d['uv_index_max'][0])}; "
            f"sunrise {d['sunrise'][0][-5:]}, sunset {d['sunset'][0][-5:]}. Tomorrow: {day(1)}.",
            "url": "https://open-meteo.com", "source": "Open-Meteo forecast", "published": datetime.now(timezone.utc).isoformat(timespec="minutes")}


def items_text(items):
    return "\n".join(f"[{n}] {i['title']} -- {i['summary']} ({i['source']}{', ' + i['published'] if i['published'] else ''})"
                     for n, i in enumerate(items, 1))


# ---------- 2. write ----------
def llm(model, system, user, max_tokens=2500, temperature=0.5):
    if not LLM_KEY:
        raise RuntimeError("No LLM key: run 'homebox llm <key>'")
    for attempt in range(3):
        try:
            res = requests.post(f"{LLM_BASE}/chat/completions", timeout=240,
                                headers={"Authorization": f"Bearer {LLM_KEY}", "Content-Type": "application/json"},
                                json={"model": model, "max_tokens": max_tokens, "temperature": temperature,
                                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            res.raise_for_status()
            return res.json()["choices"][0]["message"]["content"] or ""
        except Exception:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def fill(template, ctx):
    return re.sub(r"\{(\w+)\}", lambda m: str(ctx.get(m.group(1), m.group(0))), template)


def write(r, items):
    ctx = {"items": items_text(items), "date": datetime.now().strftime("%A %-d %B %Y"),
           "show": r["name"], "host": r.get("host", "")}
    out = {}
    for st in r["stages"]:
        text = llm(st.get("model", r.get("model")), fill(st["system"], ctx), fill(st["user"], ctx),
                   st.get("max_tokens", 2500), st.get("temperature", 0.5))
        if st.get("json"):
            m = re.search(r"\{[\s\S]*\}", text)
            data = json.loads(m.group(0)) if m else {"script": text}
            ctx.update({k: v for k, v in data.items() if isinstance(v, str)})
            out.update(data)
        else:
            ctx[st["name"]] = text.strip()
            out[st["name"]] = text.strip()
    script = (out.get("script") or "").strip()
    if len(script.split()) < 80:
        raise RuntimeError(f"Script too short ({len(script.split())} words); not publishing")
    out["script"] = script
    out.setdefault("title", f"{r['name']} for {ctx['date']}")
    return out


# ---------- 3. voice ----------
def sentences(text):
    parts = []
    for para in re.split(r"\n\s*\n", text.strip()):
        flat = re.sub(r"\s+", " ", para).strip()
        bits = [b.strip() for b in re.findall(r".+?(?:[.!?…]+[\"'”’)]*(?=\s+[\"“'‘(]?[A-Z0-9])|$)", flat) if b.strip()]
        parts += [(b, i == len(bits) - 1) for i, b in enumerate(bits) if b]
    return parts


def voice(r, script, out_mp3):
    v = (r.get("voice") or {})
    segs = [{"voice": v.get("id", "bm_george"), "text": t, "speed": float(v.get("speed", 0.95)),
             "pause": 0.75 if end else (0.55 if len(t) < 40 else 0.4)} for t, end in sentences(script)]
    with open(out_mp3, "wb") as f:
        for i in range(0, len(segs), 12):  # chunks keep each request short; the MP3s join byte for byte
            res = requests.post(f"{KOKORO}/render", timeout=600, json={"segments": segs[i:i + 12], "kbps": 128},
                                headers={"Authorization": f"Bearer {KOKORO_KEY}"})
            res.raise_for_status()
            f.write(res.content)


# ---------- 4. master ----------
def master(r, voice_mp3, out_mp3, title):
    assets = os.path.join(RECIPES, "assets", r["slug"])
    parts = [p for p in (os.path.join(assets, "intro.mp3"), voice_mp3, os.path.join(assets, "outro.mp3")) if os.path.exists(p)]
    inputs = sum((["-i", p] for p in parts), [])
    chain = "".join(f"[{i}:a]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[c];[c]loudnorm=I=-16:TP=-1.5:LRA=11[o]"
    meta = ["-metadata", f"title={title}", "-metadata", f"artist={r['name']}", "-metadata", f"album={r['name']}",
            "-metadata", "genre=Podcast", "-metadata", f"date={datetime.now():%Y}"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", chain, "-map", "[o]",
                    "-ar", "44100", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "96k", *meta, out_mp3], check=True)
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", out_mp3],
                         capture_output=True, text=True).stdout.strip()
    return int(float(dur or 0))


# ---------- 5. cover ----------
def cover(r, title, out_jpg, episode=True):
    from PIL import Image, ImageDraw, ImageFont
    c = (r.get("cover") or {})
    bg, accent, ink = c.get("bg", "#0b0f14"), c.get("accent", "#e0b44c"), c.get("ink", "#f2efe6")
    img = Image.new("RGB", (1400, 1400), bg)
    d = ImageDraw.Draw(img)
    bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    reg = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font = lambda p, s: ImageFont.truetype(p, s) if os.path.exists(p) else ImageFont.load_default()
    d.rectangle([0, 0, 1400, 24], fill=accent)
    d.text((90, 120), c.get("kicker", r["name"]).upper(), font=font(bold, 150), fill=accent)
    d.text((95, 300), c.get("subtitle", ""), font=font(reg, 54), fill=ink)
    if episode:
        words, lines, line = title.split(), [], ""
        for w in words:
            if len(line + " " + w) > 22:
                lines.append(line.strip()); line = w
            else:
                line += " " + w
        lines.append(line.strip())
        y = 620
        for ln in lines[:6]:
            d.text((90, y), ln, font=font(bold, 76), fill=ink); y += 96
        d.text((90, 1250), datetime.now().strftime("%-d %B %Y"), font=font(reg, 48), fill=accent)
    d.text((1310, 1250), c.get("mark", "APX"), font=font(bold, 48), fill=accent, anchor="ra")
    img.save(out_jpg, "JPEG", quality=88)


# ---------- 6. publish ----------
def rss(r, slug_dir):
    base = ((r.get("publish") or {}).get("public_base") or f"{FEED_BASE}/{r['slug']}").rstrip("/")
    eps = sorted((json.load(open(os.path.join(slug_dir, "episodes", f), encoding="utf-8"))
                  for f in os.listdir(os.path.join(slug_dir, "episodes")) if f.endswith(".json")),
                 key=lambda e: e["published"], reverse=True)
    m = (r.get("meta") or {})
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
           "<channel>", f"<title>{escape(r['name'])}</title>", f"<link>{escape(m.get('link', base))}</link>",
           f"<description>{escape(m.get('description', r['name']))}</description>", f"<language>{m.get('language', 'en')}</language>",
           f"<itunes:author>{escape(m.get('author', 'Apxbuild'))}</itunes:author>",
           f"<itunes:owner><itunes:name>{escape(m.get('author', 'Apxbuild'))}</itunes:name><itunes:email>{escape(m.get('email', 'hello@apxbuild.co.nz'))}</itunes:email></itunes:owner>",
           f'<itunes:image href="{base}/cover.jpg"/>', f'<itunes:category text="{escape(m.get("category", "News"))}"/>',
           f"<itunes:explicit>{'true' if m.get('explicit') else 'false'}</itunes:explicit>", "<itunes:type>episodic</itunes:type>"]
    for e in eps:
        notes = escape(e.get("description", "")) + "".join(f"&lt;br/&gt;{escape(s['title'])}: {escape(s['url'] or '')}" for s in e.get("sources", [])[:12])
        out += ["<item>", f"<title>{escape(e['title'])}</title>", f"<description>{notes}</description>",
                f'<enclosure url="{base}/episodes/{e["file"]}" length="{e["bytes"]}" type="audio/mpeg"/>',
                f"<guid isPermaLink=\"false\">{e['guid']}</guid>",
                f"<pubDate>{format_datetime(datetime.fromisoformat(e['published']))}</pubDate>",
                f"<itunes:duration>{e['duration']}</itunes:duration>", f'<itunes:image href="{base}/episodes/{e["cover"]}"/>', "</item>"]
    out += ["</channel>", "</rss>"]
    with open(os.path.join(slug_dir, "feed.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def prune(r, slug_dir):
    keep = int(r.get("keep", 30))
    eps = sorted(f for f in os.listdir(os.path.join(slug_dir, "episodes")) if f.endswith(".json"))
    for old in eps[:-keep] if len(eps) > keep else []:
        stem = old[:-5]
        for ext in (".json", ".mp3", ".jpg"):
            p = os.path.join(slug_dir, "episodes", stem + ext)
            if os.path.exists(p):
                os.remove(p)


def r2_upload(r, slug_dir, files):
    cfg = (r.get("publish") or {}).get("r2")
    acct, kid, sec = (os.environ.get(k) for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"))
    if not cfg or not (acct and kid and sec):
        return
    import boto3
    s3 = boto3.client("s3", endpoint_url=f"https://{acct}.r2.cloudflarestorage.com", aws_access_key_id=kid,
                      aws_secret_access_key=sec, region_name="auto")
    prefix = cfg.get("prefix", r["slug"]).strip("/")
    types = {".mp3": "audio/mpeg", ".jpg": "image/jpeg", ".xml": "application/rss+xml", ".json": "application/json"}
    for rel in files:
        s3.upload_file(os.path.join(slug_dir, rel), cfg["bucket"], f"{prefix}/{rel}",
                       ExtraArgs={"ContentType": types.get(os.path.splitext(rel)[1], "application/octet-stream")})


# ---------- the run ----------
def record(slug, **res):
    """Last result per show, for the screen dashboard and the MCP (works for scheduled and manual runs)."""
    path = os.path.join(DATA, "results.json")
    try:
        allr = json.load(open(path)) if os.path.exists(path) else {}
    except Exception:
        allr = {}
    allr[slug] = {**res, "at": datetime.now().astimezone().isoformat(timespec="minutes")}
    os.makedirs(DATA, exist_ok=True)
    json.dump(allr, open(path, "w"), indent=1)


def status():
    path = os.path.join(DATA, "results.json")
    try:
        res = json.load(open(path)) if os.path.exists(path) else {}
    except Exception:
        res = {}
    out = {}
    for slug, r in recipes().items():
        nxt = croniter(r["schedule"], datetime.now()).get_next(datetime).isoformat(timespec="minutes") if r.get("schedule") else None
        out[slug] = {"name": r["name"], "next": nxt, "running": slug in _running, "feed": f"{FEED_BASE}/{slug}/feed.xml",
                     "last": res.get(slug)}
    return out



def run(slug, test=False):
    r = recipes()[slug]
    if slug in _running:
        log(slug, "already running; skipped")
        return
    _running.add(slug)
    try:
        log(slug, "gathering")
        items = gather(r)
        log(slug, f"{len(items)} fresh items")
        if len(items) < int((r.get("sources") or {}).get("min_items", 3)):
            raise RuntimeError("Not enough fresh material; skipping today rather than padding")
        log(slug, "writing")
        w = write(r, items)
        if test:
            print(json.dumps({"title": w["title"], "words": len(w["script"].split()), "script": w["script"],
                              "sources": [i["url"] for i in items]}, indent=1, ensure_ascii=False))
            return w
        slug_dir = os.path.join(PODCASTS, slug)
        os.makedirs(os.path.join(slug_dir, "episodes"), exist_ok=True)
        if not os.path.exists(os.path.join(slug_dir, "cover.jpg")):
            cover(r, r["name"], os.path.join(slug_dir, "cover.jpg"), episode=False)
        stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
        mp3 = os.path.join(slug_dir, "episodes", f"{stamp}.mp3")
        with tempfile.TemporaryDirectory() as tmp:
            log(slug, f"voicing {len(w['script'].split())} words")
            raw = os.path.join(tmp, "voice.mp3")
            voice(r, w["script"], raw)
            log(slug, "mastering")
            duration = master(r, raw, mp3, w["title"])
        cover(r, w["title"], os.path.join(slug_dir, "episodes", f"{stamp}.jpg"))
        ep = {"title": w["title"], "description": w.get("description") or w["script"][:280].rsplit(" ", 1)[0] + "...",
              "file": f"{stamp}.mp3", "cover": f"{stamp}.jpg", "bytes": os.path.getsize(mp3), "duration": duration,
              "guid": f"{slug}-{stamp}", "published": datetime.now().astimezone().isoformat(timespec="seconds"),
              "script": w["script"], "sources": [{"title": i["title"], "url": i["url"]} for i in items]}
        json.dump(ep, open(os.path.join(slug_dir, "episodes", f"{stamp}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        prune(r, slug_dir)
        rss(r, slug_dir)
        r2_upload(r, slug_dir, [f"episodes/{stamp}.mp3", f"episodes/{stamp}.jpg", "cover.jpg", "feed.xml"])
        if r.get("air", True) and os.path.isdir(SHOWS):
            show_dir = os.path.join(SHOWS, r["name"].replace("/", "-"))
            os.makedirs(show_dir, exist_ok=True)
            safe = re.sub(r"[^\w .,-]", "", w["title"])[:80]
            shutil.copy(mp3, os.path.join(show_dir, f"{stamp} - {safe}.mp3"))
            for old in sorted(os.listdir(show_dir))[:-int(r.get("air_keep", 7))]:
                os.remove(os.path.join(show_dir, old))
        log(slug, f"published '{w['title']}' ({duration}s) -> {FEED_BASE}/{slug}/feed.xml")
        record(slug, ok=True, title=w["title"])
        return ep
    except Exception as ex:
        log(slug, f"FAILED: {ex}\n{traceback.format_exc()}")
        if not test:
            record(slug, ok=False, error=str(ex)[:300])
        if test:
            raise
    finally:
        _running.discard(slug)


def scheduler():
    state_path = os.path.join(DATA, "schedule.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    while True:
        now = datetime.now()
        for slug, r in recipes().items():
            if not r.get("schedule") or r.get("enabled", True) is False:
                continue
            last = datetime.fromisoformat(state[slug]) if slug in state else now
            state.setdefault(slug, now.isoformat())
            if croniter(r["schedule"], last).get_next(datetime) <= now:
                state[slug] = now.isoformat()
                json.dump(state, open(state_path, "w"))
                threading.Thread(target=run, args=(slug,), daemon=True).start()
        json.dump(state, open(state_path, "w"))
        time.sleep(30)


class Handler(SimpleHTTPRequestHandler):
    """Feeds as static files, plus GET /api/status and POST /api/run/<slug>[?test=1] (needs RUN_KEY) for the MCP."""
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/status"):
            return self._json(200, status())
        return super().do_GET()

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        key = os.environ.get("RUN_KEY", "")
        if not key or self.headers.get("Authorization", "") != "Bearer " + key:
            return self._json(401, {"error": "locked"})
        m = re.match(r"^/api/run/([\w-]+)(\?test=1)?$", self.path)
        if not m or m.group(1) not in recipes():
            return self._json(404, {"error": "no such show", "shows": list(recipes())})
        slug = m.group(1)
        if slug in _running:
            return self._json(409, {"error": "already running"})
        if m.group(2):  # script only, returned straight away (about a minute)
            try:
                w = run(slug, test=True)
                return self._json(200, {"title": w["title"], "words": len(w["script"].split()), "script": w["script"]})
            except Exception as ex:
                return self._json(500, {"error": str(ex)[:500]})
        threading.Thread(target=run, args=(slug,), daemon=True).start()
        return self._json(202, {"started": slug, "check": "/api/status"})


def serve():
    os.makedirs(PODCASTS, exist_ok=True)
    os.makedirs(DATA, exist_ok=True)
    threading.Thread(target=scheduler, daemon=True).start()
    handler = partial(Handler, directory=PODCASTS)
    print(f"factory: feeds on :8791, recipes {list(recipes())}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8791), handler).serve_forever()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if cmd == "serve":
        serve()
    elif cmd == "list":
        for slug, r in recipes().items():
            nxt = croniter(r["schedule"], datetime.now()).get_next(datetime) if r.get("schedule") else "manual"
            print(f"{slug:24} {r['name']}  next: {nxt}  feed: {FEED_BASE}/{slug}/feed.xml")
    elif cmd in ("run", "test") and len(sys.argv) > 2:
        run(sys.argv[2], test=(cmd == "test"))
    else:
        print(__doc__)
