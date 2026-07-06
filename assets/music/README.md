# Local Music Library

Drop royalty-free / CC0 audio files here and set `MUSIC_PROVIDER=local_library`
in `.env`. The pipeline picks one track per identity kit (deterministic by the
kit's pinned seed), loops/trims it to the video duration, and ducks it under
the narration automatically at render time.

## Layout

```
assets/music/
├── cinematic/   # style-specific folders are matched first (project style, lowercased)
│   └── epic_strings.mp3
├── casual/
└── ambient_loop.mp3   # root files are the fallback pool for any style
```

Supported extensions: `.mp3`, `.wav`, `.m4a`, `.ogg`.

## Where to get free, licensed tracks

Only add music you have the right to use. Good sources of CC0 / royalty-free
beds (verify the license on each track page before downloading):

- **freepd.com** — public domain (CC0) music, no attribution required.
- **Pixabay Music** (pixabay.com/music) — free for commercial use under the
  Pixabay Content License.
- **Free Music Archive** (freemusicarchive.org) — filter by CC0 or CC-BY
  (CC-BY requires attribution in your video description).
- **YouTube Audio Library** (studio.youtube.com) — free tracks; check the
  per-track attribution requirement.

Nothing in this folder is bundled with the repository — audio files here are
gitignored so licensing stays your explicit, local choice.
