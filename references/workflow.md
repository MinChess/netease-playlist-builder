# Research and Curation Workflow

## 1. Request Types and Research Paths

### A. Music festival / concert playlist

**Goal**: help the user preview the lineup and sing along live, using songs the artists are actually likely to play.

Checklist:

1. **Official information**: festival name, dates (verify the year), city/venue, day themes (e.g. rock day / rap day), full lineup. Source priority: organizer social accounts → local official news → ticketing pages → festival news accounts.
2. **Set times**: check whether published. If not, say "grouped by lineup for now, not performance order" — never invent time slots. If published, order the list by performance slot and duration.
3. **Per-artist song prediction**:
   - Recent festival/tour setlists from the last 3–6 months (live video titles/descriptions, reviews, official playlist breakdowns, performance approval notices)
   - New albums/singles (likely 1–2 new songs in the set)
   - NetEase artist hot songs (`search_netease.py hot "<artist>"`)
   - Signature / sing-along tracks
4. **Confidence labels**:
   - ★★★ recently played live / officially stated / explicitly announced for this show
   - ★★ frequently played on recent tours or similar festivals / platform hot representative track
   - ★ catalog popularity guess / artists with little public live data
5. **Identity checks**: same-name or small artists are easy to confuse (e.g. different artists named "Li Yufan"). Cross-check with official artist accounts, bios, and representative works; the NetEase artist name may differ from the poster (`太白Great White Planet`, `雾也至Woo Yeah`, `Akey圳南`).
6. **Availability checks**: verify every track on NetEase search. Move unavailable tracks to an "unavailable / other platform only" list, explain the situation, and suggest replacements.

Common pitfalls:

- Wrong festival year (always follow official sources)
- Treating "alphabetical lineup" as performance order
- NetEase only has Live / Remix / instrumental versions (keep them only if disclosed)
- Resolving covers, same-name artists, or same-name songs incorrectly (`resolve_tracks.py` filters by artist name, but still inspect `matched_title` / `matched_artist`)
- NetEase hot lists shift with new albums; verify older songs by exact title search

### B. Scene / mood / activity playlist

Decompose vague descriptions into searchable dimensions:

| Dimension | Example questions | Why it matters |
| --- | --- | --- |
| Activity | commute, coding, workout, bedtime, driving, café, rainy day | Shapes energy curve and vocal distraction |
| Mood / energy | calm → hype (1–10), happy/sad, vocals needed? | Drives selection |
| Genre | indie rock, rap, City Pop, Lo-fi, post-rock, folk, electronic | Keywords and artist pool |
| Era / language | 90s, 2000s, Mandarin/English/Japanese/Cantonese, instrumental | Narrows search |
| Size | track count / duration / looping? | Total length and repetition |

Research method:
- Sample NetEase song/search/artist hot results first
- Review track composition of popular playlists in the same scene: "core artists + mood tracks + surprise picks"
- Avoid one artist or the same hit repeated throughout; watch transitions
- Organize the candidate table into 3–4 mood phases (warm-up → focus → lift → wind-down)

### C. Seed songs / seed artists expansion

1. Extract style traits: genre, language, era, tempo, vocals, mood.
2. Expand in three ways:
   - Other popular/deep tracks by the same seed artists (2–3 per artist)
   - Similar-style/mood artists (2–3 per artist)
   - Era/language neighbors for texture
3. Order by familiarity: seeds first → new discoveries → high-resonance closing tracks.
4. Deduplicate and balance: cap each artist, avoid a single-track loop feel.

## 2. Selection Structure and Length Estimation

- Average ~4 minutes per track:
  - 60 min ≈ 15 tracks
  - 2 hours ≈ 30 tracks
  - 4 hours ≈ 60 tracks
  - 8 hours ≈ 120 tracks
- Recommended structure:
  - **Festival mix**: grouped Day 1 → Day 2; within each day by headliners/mid-tier/new acts or genre
  - **Scene playlist**: segmented by time/energy curve (open → build → peak → close)
  - **Seed expansion**: seeds → similar discoveries → emotional peak → relaxed finish
- Tag each section with a purpose (sing-along / warm-up / focus / transition / wind-down).

## 3. Candidate List Template Essentials

Use `templates/playlist-plan.md`; always include:

1. Background and assumptions (e.g. official set times not published)
2. Confidence/tag legend
3. Grouped tables:
   - Festival: `Artist | Predicted live picks | NetEase hot additions | Backups/notes`
   - Scene/other: `Section | Track | Artist | Reason | Mood/energy | Notes`
4. Count and duration estimate
5. NetEase unavailable list and replacements
6. Decisions needed from the user (curated/full, edits, privacy, playlist name)

## 4. Steps After Confirmation

1. Write the confirmed tracks into JSON (see `examples/resolve-input.example.json`), keeping `section` / `artist` / `title` / optional `aliases`.
2. Resolve IDs: `python scripts/resolve_tracks.py --input plan.json --output resolved.json`
3. Handle `unresolved` and `duplicates`:
   - Fix title/artist/alias and retry
   - Or confirm a replacement with the user
4. Inspect `matched_title` / `matched_artist`, especially Live/Remix/covers/same-name songs.
5. Dry run: `python scripts/create_playlist.py --input resolved.json`
6. After explicit confirmation: `python scripts/create_playlist.py --input resolved.json --yes --result-out outputs/playlist_result.json`
7. Check `expected_count`, `actual_count`, `missing_ids`; share the link and version notes. If writing failed mid-way, resume with `--playlist-id <id> --yes`.
