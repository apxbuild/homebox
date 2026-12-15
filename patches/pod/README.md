# Pod on the homebox

Makes Apxbuild Pod (pod.apxbuild.co.nz) voice and research on the homebox for free:

- **Voice:** homebox Kokoro instead of the Cloudflare container (billed while awake). Long parts are sent in
  pieces of about 900 characters, one at a time, so every request stays under Cloudflare's 100-second limit.
- **Search:** homebox SearXNG (via the keyed `POST /search` on the voice server) instead of Brave (paid).
- **Backups stay:** if the box is off, slow or the key is wrong, Pod quietly uses the container / Brave, so an
  episode never fails because of the box. The backup container is cut to 1 vCPU / 2 GiB and sleeps after 2 minutes.

Run on the PC that has the Pod project (Docker Desktop running):

```
cd C:\Users\User\Projects\homebox
git pull
node patches\pod\apply.mjs C:\path\to\pod-project
cd C:\path\to\pod-project
npx wrangler secret put KOKORO_URL
npx wrangler secret put KOKORO_KEY
npx wrangler deploy
```

`KOKORO_URL` and `KOKORO_KEY` are the same values DIGS Desk uses (`homebox voice-key` prints the key).
The script is safe to run twice, lists every change, and writes nothing if the code doesn't look like Pod.
