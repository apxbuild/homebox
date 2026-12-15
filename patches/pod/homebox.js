// Pod -> homebox. Added by homebox/patches/pod/apply.mjs.
// With KOKORO_URL + KOKORO_KEY set (the same two secrets DIGS Desk uses), Pod voices and researches on Cam's
// wardrobe server for free. If the box is off or slow, it falls back to the Cloudflare container / Brave, so
// episodes never fail because of the box, and the paid services only run when they're actually needed.
import { getContainer } from "@cloudflare/containers";

const base = (env) => String(env.KOKORO_URL || "").replace(/\/+$/, "");
const headers = (env) => ({ "content-type": "application/json", Authorization: "Bearer " + (env.KOKORO_KEY || "") });
const CHUNK_CHARS = 900; // each request stays well under Cloudflare's 100 s limit for tunnelled responses

async function homeboxRender(env, body) {
  const segs = body.segments || [];
  const chunks = [];
  let cur = [], size = 0;
  for (const s of segs) {
    if (cur.length && size + String(s.text || "").length > CHUNK_CHARS) { chunks.push(cur); cur = []; size = 0; }
    cur.push(s); size += String(s.text || "").length;
  }
  if (cur.length) chunks.push(cur);
  if (!chunks.length) throw new Error("no segments");
  const bufs = [];
  let duration = 0;
  for (const segments of chunks) { // one at a time: the box has two cores
    const r = await fetch(base(env) + "/render", { method: "POST", headers: headers(env), body: JSON.stringify({ ...body, segments }), signal: AbortSignal.timeout(95000) });
    if (!r.ok) throw new Error("homebox " + r.status + ": " + (await r.text()).slice(0, 200));
    duration += Number(r.headers.get("X-Duration")) || 0;
    bufs.push(new Uint8Array(await r.arrayBuffer()));
  }
  const out = new Uint8Array(bufs.reduce((a, b) => a + b.length, 0)); // the box's MP3s have no ID3/Xing header, so they join cleanly
  let o = 0;
  for (const b of bufs) { out.set(b, o); o += b.length; }
  return new Response(out, { headers: { "Content-Type": "audio/mpeg", "X-Duration": duration.toFixed(2) } });
}

// Drop-in for getContainer(env.VOICE, "kokoro"): same .fetch(Request) contract.
export function voiceHost(env) {
  return {
    async fetch(req) {
      if (env.KOKORO_URL) {
        try {
          return await homeboxRender(env, JSON.parse(await req.clone().text()));
        } catch (e) {
          console.log("homebox voice unavailable, using the Cloudflare container:", String(e));
        }
      }
      if (!env.VOICE) throw new Error("no voice server");
      return getContainer(env.VOICE, "kokoro").fetch(req);
    },
  };
}

// Same result shape as Pod's Brave search: [{ title, url, site, snippet, age }]
export async function homeboxSearch(env, q, bible = {}) {
  const days = Number(bible.recencyDays) || 0;
  const lang = (bible.region || "").toUpperCase() === "NZ" ? "en-NZ" : "en";
  const call = async (news) => {
    const r = await fetch(base(env) + "/search", { method: "POST", headers: headers(env), body: JSON.stringify({ q, news, days: news ? days || 7 : days, lang, count: 10 }), signal: AbortSignal.timeout(25000) });
    if (!r.ok) throw new Error("homebox search " + r.status);
    return r.json();
  };
  const jobs = [call(false)];
  if (bible.news) jobs.push(call(true));
  const out = [];
  for (const r of await Promise.allSettled(jobs)) {
    if (r.status !== "fulfilled") continue;
    for (const x of r.value.results || []) {
      let site = "";
      try { site = new URL(x.url).hostname.replace(/^www\./, ""); } catch {}
      out.push({ title: x.title, url: x.url, site, snippet: String(x.content || "").replace(/<[^>]+>/g, ""), age: x.published || "" });
    }
  }
  return out;
}
