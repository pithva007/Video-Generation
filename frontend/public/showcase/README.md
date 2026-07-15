# Showcase videos — drop your clips here

These files appear automatically on the public landing page (`/`). Drop an `.mp4`
in the right spot and it shows up — no code change, no rebuild. Any slot you leave
empty falls back to its gradient placeholder, so a half-filled folder still looks
finished.

## Where each file goes

| Put the file at… | Shows up as | Plays |
|---|---|---|
| `public/showcase/hero.mp4` | The big hero panel (top-right visual) | Autoplays, muted, looping |
| `public/showcase/film.mp4` | The "Press play" film frame | On hover |
| `public/showcase/work/01.mp4` … `09.mp4` | The **"Made by me"** gallery, left → right | On hover |
| `public/showcase/brands/01.mp4` … `06.mp4` | The **"For brands"** gallery, left → right | On hover |

The gallery files **must** be named `01.mp4`, `02.mp4`, `03.mp4`, … (two digits,
in order). Card 1 loads `01.mp4`, card 2 loads `02.mp4`, and so on. You don't have
to fill them all — `01.mp4` and `03.mp4` with `02.mp4` missing just leaves card 2
on its gradient.

## File tips

- **Format:** `.mp4` (H.264 + AAC) plays everywhere. That's what the pipeline already exports.
- **Muted:** the clips are muted for autoplay/hover — browsers block sound on autoplay anyway.
- **Size:** keep each clip roughly ≤ 8–10 MB so the page stays fast. A 5–10 second
  loop at 720p is plenty for a hover preview. Trim long videos before dropping them in.
- **Vertical clips** (9:16) look best in the gallery cards; the hero and film frames
  are landscape-ish and crop to fill (`object-fit: cover`).

## In production

`public/` is served as static assets, so these files ship with the frontend build.
For a large or frequently-changing library you'd move this to object storage (the
same MinIO/S3 the render pipeline uses) and point the landing `<video src>` at those
URLs — but for a fixed portfolio reel, dropping files here is the simplest thing that works.
