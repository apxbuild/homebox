// Points Apxbuild Pod at the homebox for voice + search (free), keeping Cloudflare/Brave as automatic backups.
// Usage, from anywhere:   node apply.mjs <path to the Pod project>
// Safe to run twice; it reports every change and stops without writing if anything looks unfamiliar.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(process.argv[2] || ".");
const src = path.join(root, "src");
if (!fs.existsSync(src)) { console.error(`No src/ folder in ${root}. Pass the Pod project folder.`); process.exit(1); }
const here = path.dirname(fileURLToPath(import.meta.url));
const files = fs.readdirSync(src).filter((f) => f.endsWith(".js") && f !== "homebox.js");
const read = (f) => fs.readFileSync(path.join(src, f), "utf8");
const writes = new Map();
const log = [];
const addImport = (text, names) => {
  const line = `import { ${names} } from "./homebox.js";\n`;
  if (text.includes('from "./homebox.js"')) return text;
  const m = [...text.matchAll(/^import [^\n]*\n/gm)].pop();
  return m ? text.slice(0, m.index + m[0].length) + line + text.slice(m.index + m[0].length) : line + text;
};

let searchDone = false, voiceSites = 0;
for (const f of files) {
  let t = read(f), orig = t;
  // 1. search(): homebox SearXNG first, Brave only as backup
  const sm = t.match(/(export\s+)?async function search\((\w+),\s*(\w+),\s*(\w+)\)\s*\{/);
  if (sm && !t.includes("homeboxSearch")) {
    const [all, ex = "", e, q, b] = sm;
    t = t.replace(all, `${ex}async function search(${e}, ${q}, ${b}) {\n  if (${e}.KOKORO_URL) {\n    try {\n      const hits = await homeboxSearch(${e}, ${q}, ${b});\n      if (hits.length) return hits;\n    } catch (err) {\n      console.log("homebox search unavailable, using Brave:", String(err));\n    }\n  }\n  return searchBrave(${e}, ${q}, ${b});\n}\nasync function searchBrave(${e}, ${q}, ${b}) {`);
    t = addImport(t, "homeboxSearch");
    searchDone = true; log.push(`${f}: search() now tries the homebox first, Brave as backup`);
  } else if (t.includes("homeboxSearch")) searchDone = true;
  // 2. voice: every getContainer(env.VOICE, "kokoro") -> voiceHost(env)
  const vre = /getContainer\((\w+)\.VOICE,\s*["']kokoro["']\)/g;
  const n = (t.match(vre) || []).length;
  if (n) {
    t = t.replace(vre, "voiceHost($1)");
    t = t.replace(/if \(!(\w+)\.VOICE\)/g, "if (!$1.VOICE && !$1.KOKORO_URL)");
    t = addImport(t, "voiceHost");
    voiceSites += n; log.push(`${f}: ${n} voice call(s) now use the homebox first, container as backup`);
  } else if (t.includes("voiceHost(")) voiceSites++;
  // 3. container sleeps sooner when it is used (billed while awake)
  if (/class(\s+\w+)? extends Container/.test(t) && /sleepAfter = ["']\d+m["']/.test(t) && !/sleepAfter = ["']2m["']/.test(t)) {
    t = t.replace(/sleepAfter = ["']\d+m["']/, 'sleepAfter = "2m"');
    log.push(`${f}: backup voice container sleeps after 2 minutes idle`);
  }
  if (t !== orig) writes.set(path.join(src, f), t);
}
if (!searchDone || !voiceSites) {
  console.error(`Stopped, nothing written: couldn't find ${!searchDone ? "search()" : ""} ${!voiceSites ? 'getContainer(env.VOICE, "kokoro")' : ""} in ${src}`);
  process.exit(1);
}
// 4. smaller backup container (memory is what Cloudflare bills)
for (const name of ["wrangler.jsonc", "wrangler.json", "wrangler.toml"]) {
  const p = path.join(root, name);
  if (!fs.existsSync(p)) continue;
  let w = fs.readFileSync(p, "utf8"), o = w;
  if (name.endsWith(".toml")) w = w.replace(/instance_type\s*=\s*"(standard[^"]*|basic)"/, 'instance_type = { vcpu = 1, memory_mib = 2048, disk_mb = 4000 }');
  else w = w.replace(/"instance_type"\s*:\s*"(standard[^"]*|basic)"/, '"instance_type": { "vcpu": 1, "memory_mib": 2048, "disk_mb": 4000 }');
  if (w !== o) { writes.set(p, w); log.push(`${name}: backup container cut to 1 vCPU / 2 GiB`); }
}
writes.set(path.join(src, "homebox.js"), fs.readFileSync(path.join(here, "homebox.js"), "utf8"));
for (const [p, t] of writes) fs.writeFileSync(p, t);
console.log(log.concat(["src/homebox.js written"]).map((l) => "  - " + l).join("\n"));
console.log(`\nNext (in ${root}):\n  npx wrangler secret put KOKORO_URL   (same value as DIGS Desk)\n  npx wrangler secret put KOKORO_KEY   (homebox voice-key)\n  npx wrangler deploy`);
