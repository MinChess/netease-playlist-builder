---
name: netease-playlist-builder
description: Curate and create NetEase Cloud Music playlists from a music festival lineup, a scene, mood, style, or seed songs. Researches official info and recent setlists, prepares a confidence-tagged candidate list for user confirmation, verifies NetEase availability, and only after explicit confirmation creates the playlist and adds tracks to the user's account. Use for requests like "make a playlist for this festival", "a late-night coding playlist", "playlist in the style of these songs", or "curate and create a NetEase playlist".
---

# NetEase Playlist Builder (`netease-playlist-builder`)

## When to use

- **Music festival / concert playlists**: lineup poster, official link, date or city, pre-study mixes, sing-along picks, split by day
- **Scene / mood / activity playlists**: commute, workout, late-night coding, rainy day, café, running, sleep
- **Style / era / language themes**: City Pop, Chinese rock, Lo-fi, 90s Cantopop, instrumental post-rock
- **Seed songs / artists**: expand from a few reference tracks or artists
- **Refine an existing theme**: add popular tracks, verify playable versions, trim a candidate list
- **Create after confirmation**: write the confirmed track list into the user's NetEase account

## Core principles

1. **Clarify first**: if key details are missing (scene, target size, whether to actually create), ask 1–3 focused questions. Infer what is reasonably inferable; do not interrogate the user.
2. **Research before selecting**: prefer official/primary sources, recent live setlists, and real platform data over memory.
3. **List first, create later**: present a candidate list for confirmation. **Never call any write API until the user explicitly confirms.** `create_playlist.py` is dry-run by default and requires `--yes`.
4. **Only include NetEase-playable tracks**: verify each candidate through NetEase search. Put unavailable or other-platform-only tracks in a separate section with replacement suggestions.
5. **Respect user preferences**: follow deletions/replacements/length limits strictly; do not add unconfirmed tracks.
6. **Protect credentials**: never print or commit cookies/private keys. `.cache/` is git-ignored; delete temporary session files after the task.
7. **Create only, do not mutate existing playlists**: never delete, rename, or modify existing playlists unless explicitly requested.
8. **State uncertainty**: tag predictions (e.g. likely festival songs) with confidence; disclose version differences (Live / Remix / instrumental).

## Workflow

### Step 0: Clarify the request

Identify the request type and fill in key parameters:

- **Festival / concert**: name, date, city/venue, lineup (image/link/text), combined vs. per-day, whether to predict likely songs
- **Scene / mood / style**: activity, mood/energy, language/era, target duration or track count, artists/styles to exclude
- **Seed songs / artists**: seeds, expansion scope (same artist / same style / cross-language), exclusions
- **Common**: playlist name, target count/duration, public or private, whether to create directly after confirmation

If only "whether to create" is unclear, produce the list first and create after the user confirms.

### Step 1: Research

Choose the research path by request type (details in `references/workflow.md`):

- **Festival / concert**
  1. Search official lineup, dates, day themes, and set times (organizer social posts, local news, ticketing pages)
  2. For each artist, search setlists from the last 3–6 months of festivals/tours plus new albums/singles
  3. Predict likely songs with confidence labels: officially stated / recently played live / popular signature / speculative
- **Scene / mood / style**
  1. Decompose into searchable dimensions: energy, mood, genre, era, language, instrumental vs. vocal, BPM
  2. Search reference playlists/charts/reviews and combine with NetEase hot tracks and artist pages
- **Seed songs / artists**
  1. Extract genre, mood, era, language, and vocal traits from the seeds
  2. Expand via similar artists, genre hot tracks, and related playlists; avoid stacking a single artist

Use the read-only search script to get real NetEase data (hot tracks, song IDs, albums, durations):

```bash
python scripts/search_netease.py song "West Lake Miserable Faith" --limit 5
python scripts/search_netease.py artist "Miserable Faith"
python scripts/search_netease.py hot "Miserable Faith" --limit 20
python scripts/search_netease.py playlist 18756069297
```

### Step 2: Build the candidate list and ask for confirmation

Use `templates/playlist-plan.md` (write a file and summarize in chat):

- Background, assumptions, and confidence legend
- Grouped tables (sections such as Day 1 / Day 2 / mood phases) with primary picks, popular additions, backups, reasons/confidence
- Count and duration estimate (~4 minutes per track)
- NetEase unavailable / other-platform-only list with replacement suggestions
- Explicit decisions needed from the user (curated vs. full, edits, public/private, playlist name)

**Stop and wait for the user's confirmation or edits.** Do not write anything before confirmation.

### Step 3: Resolve and verify track IDs

Turn the confirmed list into JSON (see `examples/resolve-input.example.json`) and resolve real NetEase song IDs:

```bash
python scripts/resolve_tracks.py --input outputs/plan.json --output outputs/resolved.json
```

- Inspect `unresolved` and `duplicates`: fix titles/artists/aliases or confirm replacements with the user
- Check `matched_title` / `matched_artist` for wrong versions or same-name artists
- The script reports duplicates separately; the first occurrence wins
- Prefer studio versions; when only Live/Remix exists, keep it and disclose it in delivery

### Step 4: Create the NetEase playlist

Dry-run first:

```bash
python scripts/create_playlist.py --input outputs/resolved.json
```

After explicit user confirmation and verifying the summary, run with `--yes`:

```bash
python scripts/create_playlist.py --input outputs/resolved.json --yes --result-out outputs/playlist_result.json
```

Success returns the playlist ID, link, expected/actual track counts, and missing IDs. Share the link:

```
https://music.163.com/#/playlist?id=<playlist_id>
```

If adding tracks fails after the playlist is created, the script saves the partial result and prints a resume hint; continue with the same resolved file:

```bash
python scripts/create_playlist.py --input outputs/resolved.json --yes --playlist-id <playlist_id>
```

Resume mode checks tracks already in the playlist and only adds missing IDs.

### Step 5: Deliver and record

- Report playlist name, link, track count, account nickname, replacements, and Live/Remix notes
- Save the final list and result under `outputs/` (or a user-specified location)
- Delete temporary `.cache/netease_session.json` if no longer needed
- If the project has `MEMORY.md`, record the playlist ID, name, link, and key decisions

## Authentication

Creating a playlist requires a logged-in NetEase session (`MUSIC_U` and `__csrf`). Resolution order:

1. **NetEase desktop client on Windows (recommended, no API key)**

   ```bash
   python scripts/export_client_cookie.py --check
   ```

   Decrypts the local Chromium cookie store (`webapp91x64/Cookies` + `LocalPrefs.json`, DPAPI + AES-GCM) into `.cache/netease_session.json` and prints only cookie names and nickname.

2. **Environment variables**

   ```bash
   export NETEASE_COOKIE="MUSIC_U=...; __csrf=..."
   # or
   export NETEASE_MUSIC_U="..." NETEASE_CSRF="..."
   ```

3. **QR login (experimental)**

   ```bash
   python scripts/qr_login.py --qr-out .cache/netease_login_qr.png
   ```

   NetEase may reject QR login with `8821` due to risk control. If that happens, use option 1 or copy cookies from a logged-in browser.

> The official `@music163/ncm-cli` + `NetEase/skills` can also create playlists, but require a NetEase Open Platform `appId`/`privateKey`. This skill does not depend on it.

## Scripts

| Script | Purpose | Side effects |
| --- | --- | --- |
| `scripts/search_netease.py` | Search songs/artists, artist hot songs, playlist detail | Read-only |
| `scripts/export_client_cookie.py` | Export session from local NetEase client (Windows) | Writes `.cache/` |
| `scripts/qr_login.py` | Experimental QR login (may hit 8821) | Writes `.cache/` |
| `scripts/resolve_tracks.py` | Resolve list to NetEase song IDs, dedupe, report unresolved | Read-only network; writes output file |
| `scripts/create_playlist.py` | Create playlist, add tracks, verify; dry-run unless `--yes` | **Writes NetEase account** |
| `scripts/netease_common.py` | Shared library: WEAPI, cookies, search, resolve, write APIs | — |

Install dependencies:

```bash
pip install -r requirements.txt
```

## Robustness

- **Network retries**: read requests retry transient 429/5xx/timeouts with exponential backoff; write requests do not auto-retry to avoid duplicate playlists/tracks
- **Atomic files**: JSON outputs and cached sessions are written atomically
- **Per-item isolation**: one failed track lookup never aborts the rest of the list; it is reported in `unresolved`
- **Structured errors**: scripts print JSON errors and return non-zero exit codes; no tracebacks for expected failures
- **Partial-write recovery**: failed track batches record the created playlist ID and support `--playlist-id ... --yes` resume
- **Input validation**: empty names, invalid IDs, missing cookies, and unresolved tracks are rejected before any write
- **Safety guards**: cookies are never printed; `create_playlist.py` without `--yes` is a pure dry run

## File conventions

- Session/cache: `.cache/` (never commit or print)
- Candidate lists, final order, and creation results: `outputs/YYYY-MM-DD_<topic>/` or a user-specified folder
- Example names: `2026-12-21_festival-playlist-plan.md`, `plan.json`, `resolved.json`, `playlist_result.json`

## References

- `references/workflow.md`: research playbooks, confidence rubric, selection structure, duration estimates
- `references/networking-and-auth.md`: NetEase endpoints, WEAPI, cookie decryption, pitfalls (8821, Live-only, aliases)
- `templates/playlist-plan.md`: candidate list Markdown template
- `examples/resolve-input.example.json`: resolver input example
- `README.md`: installation and usage (Chinese)
