# Deploying the frontend to Vercel

## The one thing to understand first

Vercel hosts **only this frontend**. Your backend (FastAPI + Celery + Redis + Postgres
+ MinIO) does not run on Vercel. That splits the deployed site in two:

- **Landing page (`/`) + Contact button → works immediately.** Fully static, no backend.
- **Studio app (`/studio`, login, projects, generation) → needs the backend.** It stays
  broken until you host the backend somewhere public and point `BACKEND_API_URL` at it.

So you can ship the marketing site + WhatsApp contact today, and wire the studio later.

---

## Step 1 — Import the repo on Vercel

1. vercel.com → **Add New → Project** → import `pithva007/Video-Generation`.
2. **Root Directory: `frontend`** ← this is the critical setting. The repo is a monorepo;
   the Next app is in `frontend/`, not the root. Set this or the build fails.
3. Framework preset auto-detects as **Next.js**. Build command `next build` and output are
   automatic — leave them.
4. Deploy. The landing page will be live at your `*.vercel.app` URL.

## Step 2 — Environment variables (Vercel → Settings → Environment Variables)

| Variable | Needed for | Value |
|---|---|---|
| `BACKEND_API_URL` | The studio app only | Public URL of your deployed backend, e.g. `https://api.yourdomain.com`. Omit until the backend is hosted. |

The landing + Contact button need **no** env vars. Redeploy after adding one.

## Step 3 — Point your domain (optional)

Vercel → Settings → Domains → add your domain and follow the DNS instructions.

---

## The WhatsApp Contact button

**Where to put your number:** open `frontend/public/landing.html`, find this line near the
top of the `<script>` block (search for `WHATSAPP_NUMBER`):

```js
const WHATSAPP_NUMBER = "910000000000";   // ← replace with your number
```

International format, **digits only** — no `+`, spaces, or dashes, and include the country
code:

| Your number | Put this |
|---|---|
| +91 98765 43210 (India) | `"919876543210"` |
| +1 (415) 555-0100 (US) | `"14155550100"` |

That one value powers all three contact paths: the nav **Contact us** button, the
**Message us on WhatsApp** link in the contact section, and the **Send brief** form (which
opens WhatsApp pre-filled with whatever the visitor typed). Optionally edit
`WHATSAPP_GREETING` on the next line to change the default opening message.

Commit + push, and Vercel redeploys automatically.

---

## Showcase videos

Drop `.mp4` files into `frontend/public/showcase/` (see the README there). They ship with
the build and appear on the landing automatically. Keep them small (≤ ~10 MB each) —
Vercel serves them as static assets and large files slow the deploy and the page.

---

## Hosting the backend later (for the studio app)

When you want `/studio` to work in production, host the backend (the `docker-compose`
stack) on any provider that runs containers — Railway, Render, Fly.io, a VPS, etc. — get a
public HTTPS URL, then set `BACKEND_API_URL` on Vercel to that URL and redeploy. Nothing in
the frontend changes; the proxy reads that variable.
