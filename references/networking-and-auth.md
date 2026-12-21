# NetEase Endpoints, Sessions, and Pitfalls

## 1. Read-Only Endpoints (no login)

| Purpose | Request |
| --- | --- |
| Search songs | `GET https://music.163.com/api/search/get/web?s=<kw>&type=1&limit=10&offset=0` |
| Search artists | `GET https://music.163.com/api/search/get/web?s=<kw>&type=100&limit=5&offset=0` |
| Artist hot songs | `GET https://music.163.com/api/v1/artist/<artist_id>` → `hotSongs` |
| Playlist detail | `GET https://music.163.com/api/v6/playlist/detail?id=<playlist_id>&n=1000` |

Send `User-Agent` and `Referer: https://music.163.com/`. Search results use `ar` (artists), `al` (album), `dt` (duration ms), `id`; some older endpoints use `artists`/`album`/`duration`. `netease_common.simplify_song` handles both.

## 2. Write Endpoints (WEAPI, login required)

Playlist creation and track addition use WEAPI encryption:

- AES-CBC encrypt JSON once (key=`0CoJUm6Qyw8W8jud`, iv=`0102030405060708`), then encrypt again with a random 16-character secret key
- Reverse the secret key and RSA-encrypt it (exponent `010001`, modulus in `netease_common.py`) to produce `encSecKey`
- POST to `https://music.163.com/weapi/playlist/create?csrf_token=<__csrf>`
  - Payload: `name`, `privacy` (`"0"` public / `"10"` private), `type: "NORMAL"`, `description`, `csrf_token`
- Add tracks: POST `https://music.163.com/weapi/playlist/manipulate/tracks?csrf_token=<__csrf>`
  - Payload: `op: "add"`, `pid`, `trackIds: JSON.stringify([id...])`, `csrf_token`
  - Batch ~50 tracks with >=1 second between batches

## 3. Session Sources

Write endpoints need `MUSIC_U` and `__csrf` cookies (CSRF is also passed in URL/params).

### Option 1: Local desktop client (Windows, recommended)

NetEase PC client embeds Chromium CEF; profile directory is usually:

```
%LOCALAPPDATA%\Netease\CloudMusic\webapp91x64\
  Cookies
  LocalPrefs.json
```

Cookie values are Chromium `v10/v11` format: `v10` + 12-byte nonce + AES-GCM ciphertext (with tag). The key comes from `os_crypt.encrypted_key` in `LocalPrefs.json`: base64-decode, strip the `DPAPI` prefix, then Windows DPAPI (`win32crypt.CryptUnprotectData`) to recover a 32-byte AES key.

`scripts/export_client_cookie.py` auto-detects the client directory, decrypts cookies, prints only cookie names, and writes `.cache/netease_session.json` atomically.

> Security: `netease_session.json` is equivalent to an account session. Never print it, commit it, or paste it in chat; delete it when no longer needed.

### Option 2: Environment variables

```bash
export NETEASE_COOKIE="MUSIC_U=...; __csrf=..."
# or
export NETEASE_MUSIC_U="..." NETEASE_CSRF="..."
```

### Option 3: QR login (experimental)

`scripts/qr_login.py` calls the web QR endpoints (`/api/login/qrcode/unikey` + `/api/login/qrcode/client/login`) and attaches local client fingerprint cookies when available. NetEase may respond with:

```
8821 Please switch login method or upgrade and try again
```

When that happens, use Option 1 (client session) or copy cookies from a logged-in browser.

### Official CLI (requires API key)

Official `@music163/ncm-cli` + [NetEase/skills](https://github.com/NetEase/skills) can also create playlists and add tracks, but require applying for `appId` + `privateKey` on the NetEase Open Platform. Without credentials, even `--help` is blocked and login fails with an RSA signature error. This skill does not depend on it.

## 4. Pitfalls and Robustness Notes

- **Unavailable / Live-only tracks**: older or new tracks may only exist as Live/Remix/instrumental versions. `resolve_tracks.py` reports what it finds; disclose Live versions or swap in another playable track by the same artist.
- **Same-name artists and songs**: for example, multiple artists named "Li Yufan". `resolve_tracks.py` filters by artist name, but inspect `matched_artist` / `matched_title`; add `aliases` when needed.
- **Artist name differences**: poster names may include extra spaces/English (`Kawa`, `雾也至Woo Yeah`, `太白Great White Planet`). Confirm with `search_netease.py artist`.
- **Hot lists != setlists**: `hot` reflects platform popularity and suits "popular additions"; live predictions still need setlist research.
- **Duplicates**: duets may appear under two artists; `resolve_tracks.py` removes duplicate NetEase IDs and reports them in `duplicates` (first occurrence wins).
- **Write confirmation**: `create_playlist.py` without `--yes` is a dry run. Only pass `--yes` after explicit user confirmation.
- **Partial failure recovery**: if adding tracks fails after playlist creation, the JSON result contains `playlist_id`, `added_count`, and `failed_ids`; resume with `--playlist-id <id> --yes`, which only adds missing tracks.
- **Network retries**: reads retry 429/5xx/timeouts with exponential backoff; writes never auto-retry to avoid duplicates.
- **Rate limiting**: 0.2–0.3s between searches, ~1.2s between track batches.
- **Cross-platform**: client cookie decryption is Windows-only; use `NETEASE_COOKIE` on macOS/Linux.
- **Config locations**: cache defaults to `<skill>/.cache/netease_session.json`; override with `--cache`.
