# Apxbuild Pod voice server: Kokoro-82M (ONNX, CPU) behind a tiny HTTP API.
# Homebox copy: when KOKORO_KEY is set, POST /render needs 'Authorization: Bearer <KOKORO_KEY>'.
#   POST /speak   {"text":"...","voice":"bm_george"} -> audio/wav   (SUB/WAVE "Remote" voice contract)
#                 Open to other containers on the box; anything arriving through the Cloudflare tunnel needs the key.
#   POST /search  {"q":"...","news":false,"days":7,"lang":"en-NZ","count":10} -> {"results":[{title,url,content,published}]}
#                 Key required. Lets Cloudflare workers (Pod) use the box's SearXNG instead of a paid search API.
#   GET  /health  -> {"ok": true}
#   POST /render  {"segments":[{"voice":"af_heart","text":"...","speed":1.0,"pause":0.35}], "kbps":64}
#                 -> audio/mpeg (mono, 24 kHz), header X-Starts: JSON list of segment start times (seconds)
# The MP3 has no ID3/Xing header, so parts rendered separately can be joined byte for byte.
import ipaddress, io, json, os, re, subprocess, threading, urllib.parse, urllib.request, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
from kokoro_onnx import Kokoro

MODEL_DIR = os.environ.get("MODEL_DIR", "/models")
SR = 24000
_kokoro = None
_lock = threading.Lock()
LEXICON = json.load(open(os.path.join(os.path.dirname(__file__), "lexicon.json"), encoding="utf-8"))
_LEX = [(re.compile(r"\b" + re.escape(k) + r"\b", re.I), v) for k, v in sorted(LEXICON.items(), key=lambda kv: -len(kv[0]))]


def kokoro():
    global _kokoro
    if _kokoro is None:
        _kokoro = Kokoro(os.path.join(MODEL_DIR, "kokoro-v1.0.onnx"), os.path.join(MODEL_DIR, "voices-v1.0.bin"))
    return _kokoro


def say(text):
    """Respell words Kokoro gets wrong (te reo Maori, brand names)."""
    for rx, rep in _LEX:
        text = rx.sub(rep, text)
    return text


def chunks(text, limit=320):
    """Kokoro sounds best on ~100-200 token utterances: split on sentences, then on commas."""
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?…])\s+", text.strip()):
        if len(s) > limit:
            parts = re.split(r"(?<=[,;:])\s+", s)
        else:
            parts = [s]
        for p in parts:
            if cur and len(cur) + len(p) + 1 > limit:
                out.append(cur)
                cur = p
            else:
                cur = (cur + " " + p).strip()
    if cur:
        out.append(cur)
    return out or [text]


def lang_for(voice):
    return "en-gb" if voice[:1] == "b" else "en-us"


def render(segments):
    k = kokoro()
    pieces, starts, t = [], [], 0.0
    for seg in segments:
        voice = seg.get("voice") or "af_heart"
        speed = float(seg.get("speed") or 1.0)
        pause = float(seg.get("pause") if seg.get("pause") is not None else 0.35)
        starts.append(round(t, 2))
        for c in chunks(say(seg.get("text", ""))):
            if not c.strip():
                continue
            with _lock:
                audio, sr = k.create(c, voice=voice, speed=speed, lang=lang_for(voice))
            pieces.append(audio.astype(np.float32))
            t += len(audio) / SR
            gap = np.zeros(int(SR * 0.12), dtype=np.float32)
            pieces.append(gap)
            t += len(gap) / SR
        gap = np.zeros(int(SR * pause), dtype=np.float32)
        pieces.append(gap)
        t += len(gap) / SR
    wav = np.concatenate(pieces) if pieces else np.zeros(SR, dtype=np.float32)
    peak = float(np.max(np.abs(wav))) or 1.0
    wav = wav * (0.89 / peak)  # about -1 dBFS peak; Kokoro levels are steady so parts match
    return wav, starts, len(wav) / SR


def to_mp3(wav, kbps):
    pcm = (np.clip(wav, -1, 1) * 32767).astype("<i2").tobytes()
    p = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0",
         "-c:a", "libmp3lame", "-b:a", f"{kbps}k", "-write_xing", "0", "-id3v2_version", "0",
         "-f", "mp3", "pipe:1"],
        input=pcm, capture_output=True, check=True)
    return p.stdout


def to_wav(wav):
    pcm = (np.clip(wav, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm)
    return buf.getvalue()


def search(body):
    """One SearXNG query (free, runs on the box). days -> SearXNG time_range."""
    q = str(body.get("q") or "").strip()[:300]
    if not q:
        raise ValueError("no q")
    days = int(body.get("days") or 0)
    rng = "" if not days else "day" if days <= 1 else "week" if days <= 7 else "month" if days <= 31 else "year"
    params = {"q": q, "format": "json", "categories": "news" if body.get("news") else "general",
              "language": str(body.get("lang") or "en"), "safesearch": "1"}
    if rng:
        params["time_range"] = rng
    url = os.environ.get("SEARXNG_URL", "http://searxng:8080").rstrip("/") + "/search?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "homebox-kokoro", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    out = []
    for x in data.get("results", [])[: max(1, min(int(body.get("count") or 10), 30))]:
        out.append({"title": x.get("title", ""), "url": x.get("url", ""), "content": x.get("content", ""),
                    "published": x.get("publishedDate") or ""})
    return out


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _local(self):
        """True for requests from inside the box (other containers, LAN), never for tunnel traffic."""
        if self.headers.get("Cf-Connecting-Ip") or self.headers.get("Cf-Ray"):
            return False
        try:
            return ipaddress.ip_address(self.client_address[0]).is_private
        except ValueError:
            return False

    def _send(self, code, body, ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/health"):
            kokoro()
        return self._send(200, b'{"ok":true}')  # any GET answers, so the platform's readiness ping passes

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))  # always drain, so keep-alive stays in step
        key = os.environ.get("KOKORO_KEY", "")
        keyed = self.headers.get("Authorization", "") == "Bearer " + key
        if self.path.startswith("/speak"):
            if key and not keyed and not self._local():
                return self._send(401, b'{"error":"locked"}')
            try:
                body = json.loads(raw or b"{}")
                text = str(body.get("text") or "").strip()
                if not text:
                    return self._send(400, b'{"error":"no text"}')
                voice = str(body.get("voice") or "") or os.environ.get("DEFAULT_VOICE", "bm_george")
                wav, _, _ = render([{"voice": voice, "text": text, "speed": float(body.get("speed") or 1.0), "pause": 0.15}])
                return self._send(200, to_wav(wav), "audio/wav")
            except Exception as e:  # report, never crash the server
                return self._send(500, json.dumps({"error": str(e)[:500]}).encode())
        if key and not keyed:
            return self._send(401, b'{"error":"locked"}')
        if self.path.startswith("/search"):
            try:
                return self._send(200, json.dumps({"results": search(json.loads(raw or b"{}"))}).encode())
            except Exception as e:
                return self._send(502, json.dumps({"error": str(e)[:300]}).encode())
        if not self.path.startswith("/render"):
            return self._send(404, b'{"error":"not found"}')
        try:
            body = json.loads(raw or b"{}")
            segs = body.get("segments") or []
            if not segs:
                return self._send(400, b'{"error":"no segments"}')
            wav, starts, dur = render(segs)
            mp3 = to_mp3(wav, int(body.get("kbps") or 64))
            self._send(200, mp3, "audio/mpeg", {"X-Starts": json.dumps(starts), "X-Duration": f"{dur:.2f}"})
        except Exception as e:  # report, never crash the server
            self._send(500, json.dumps({"error": str(e)[:500]}).encode())

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    threading.Thread(target=kokoro, daemon=True).start()  # warm the model while the port opens
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
