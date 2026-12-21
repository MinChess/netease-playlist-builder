#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared NetEase Cloud Music helpers for the netease-playlist-builder skill.

No third-party NetEase SDK is required. Public search / artist endpoints are
used for research; WEAPI endpoints with the user's own logged-in session are
used for playlist creation.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import requests
from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

BASE = "https://music.163.com"
SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = SKILL_ROOT / ".cache"
DEFAULT_SESSION_PATH = DEFAULT_CACHE_DIR / "netease_session.json"

DEFAULT_TIMEOUT = 20
DEFAULT_RETRIES = 3
DEFAULT_BATCH_SIZE = 50

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Referer": "https://music.163.com/",
}

# NetEase WEAPI parameters (public, widely documented constants).
_MODULUS = int(
    "00e0b509f6259df8642dbc35662901477df22677ec152b5ff68ace615bb7b725152b3ab17a876aea8a5aa76d2e417629ec4ee341f56135fccf695280104e0312ecbda92557c93870114af6c9d05c4f7f0c3685b7a46bee255932575cce10b424d813cfe4875d3e82047b97ddef52741d546b8e289dc6935b3ece0462db0a22b8e7",
    16,
)
_PUBKEY = 0x010001
_IV = b"0102030405060708"
_NONCE = b"0CoJUm6Qyw8W8jud"


class NeteaseError(RuntimeError):
    """Raised when a NetEase request or operation fails."""


class PlaylistAddError(NeteaseError):
    """Raised when adding tracks to a playlist fails mid-way.

    Attributes:
        playlist_id: Playlist that was already created / is being written.
        added: Number of tracks successfully submitted before the failure.
        failed_ids: Track IDs in the batch that failed.
    """

    def __init__(self, message: str, playlist_id: int, added: int, failed_ids: Sequence[int]):
        super().__init__(message)
        self.playlist_id = int(playlist_id)
        self.added = int(added)
        self.failed_ids = [int(x) for x in failed_ids]


# ---------------------------------------------------------------------------
# Filesystem helpers
# ---------------------------------------------------------------------------
def atomic_write_text(path: Path, text: str, sensitive: bool = False) -> None:
    """Write text atomically so a crash never leaves a truncated JSON file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.remove(tmp_name)
            except OSError:
                pass
    if sensitive and os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# WEAPI encryption
# ---------------------------------------------------------------------------
def _aes_encrypt(text: bytes, key: bytes) -> bytes:
    padder = sym_padding.PKCS7(128).padder()
    data = padder.update(text) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(_IV)).encryptor()
    return base64.b64encode(encryptor.update(data) + encryptor.finalize())


def _rsa_encrypt(key: bytes) -> str:
    m = int.from_bytes(key[::-1], "big")
    return format(pow(m, _PUBKEY, _MODULUS), "x").zfill(256)


def weapi(data: Dict[str, Any]) -> Dict[str, str]:
    """Return ``params`` / ``encSecKey`` for a NetEase WEAPI POST body."""
    text = json.dumps(data, separators=(",", ":")).encode("utf-8")
    secret = base64.b64encode(os.urandom(12))[:16]
    return {
        "params": _aes_encrypt(_aes_encrypt(text, _NONCE), secret).decode("ascii"),
        "encSecKey": _rsa_encrypt(secret),
    }


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------
def _request_json(
    method: str,
    url: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    data: Optional[Dict[str, Any]] = None,
    session: Optional[requests.Session] = None,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
) -> Any:
    """Perform an HTTP request and parse JSON, with retries for transient errors.

    Write endpoints should pass ``retries=1`` so a timeout never duplicates a
    playlist or a batch of tracks.
    """
    sess = session
    if sess is None:
        sess = requests.Session()
        sess.headers.update(DEFAULT_HEADERS)

    attempts = max(1, int(retries))
    last_error: Optional[Exception] = None
    for attempt in range(attempts):
        try:
            response = sess.request(method, url, params=params, data=data, timeout=timeout)
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = NeteaseError(f"HTTP {response.status_code} from {url}")
            elif response.status_code >= 400:
                raise NeteaseError(f"HTTP {response.status_code} from {url}: {response.text[:200]!r}")
            else:
                try:
                    return response.json()
                except ValueError as exc:
                    raise NeteaseError(f"Invalid JSON response from {url}: {response.text[:200]!r}") from exc
        except requests.RequestException as exc:
            last_error = exc
        if attempt + 1 < attempts:
            time.sleep(0.6 * (2 ** attempt))
    raise NeteaseError(f"Request failed after {attempts} attempt(s): {last_error}")


def _get_json(
    url: str,
    params: Optional[Dict[str, Any]] = None,
    session: Optional[requests.Session] = None,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
) -> Any:
    return _request_json(
        "GET",
        url,
        params=params,
        session=session,
        timeout=timeout,
        retries=retries,
    )


# ---------------------------------------------------------------------------
# Cookies & sessions
# ---------------------------------------------------------------------------
def parse_cookie_string(raw: str) -> Dict[str, str]:
    """Parse ``k=v; k2=v2`` into a dict (ignores empty keys/values)."""
    cookies: Dict[str, str] = {}
    for part in (raw or "").split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key:
            cookies[key] = value
    return cookies


def session_from_cookies(cookies: Dict[str, str]) -> requests.Session:
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    session.cookies.update(cookies)
    return session


def _client_root_candidates() -> List[Path]:
    roots: List[Path] = []
    env = os.environ.get("NETEASE_CLIENT_ROOT")
    if env:
        roots.append(Path(env))
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            roots += [
                Path(local) / "Netease" / "CloudMusic",
                Path(local) / "NetEase" / "CloudMusic",
            ]
    return roots


def find_client_root(client_root: Optional[str] = None) -> Optional[Path]:
    candidates: List[Path] = [Path(client_root)] if client_root else []
    candidates += _client_root_candidates()
    for path in candidates:
        if (path / "webapp91x64" / "Cookies").exists() and (path / "webapp91x64" / "LocalPrefs.json").exists():
            return path
    return None


def export_client_cookies(client_root: Optional[str] = None) -> Dict[str, str]:
    """Decrypt NetEase PC client (Chromium CEF) cookies on Windows.

    Reads ``webapp91x64/Cookies`` + ``webapp91x64/LocalPrefs.json`` and decrypts
    Chromium v10/v11 values (AES-GCM key protected by Windows DPAPI).
    Returns a dict of ``*.music.163.com`` cookies including MUSIC_U and __csrf.
    """
    if os.name != "nt":
        raise NeteaseError(
            "Local client cookie export is only supported on Windows. "
            "Set NETEASE_COOKIE='MUSIC_U=...; __csrf=...' instead."
        )
    try:
        import win32crypt  # type: ignore
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:  # pragma: no cover
        raise NeteaseError("Missing dependencies. Run: pip install pywin32 cryptography") from exc

    root = find_client_root(client_root)
    if root is None:
        raise NeteaseError(
            "NetEase Cloud Music client data not found. "
            "Pass --client-root or set NETEASE_CLIENT_ROOT."
        )

    profile_dir = root / "webapp91x64"
    prefs_path = profile_dir / "LocalPrefs.json"
    cookies_path = profile_dir / "Cookies"
    try:
        prefs = json.loads(prefs_path.read_text(encoding="utf-8"))
        encrypted_key = base64.b64decode(prefs["os_crypt"]["encrypted_key"])
    except Exception as exc:
        raise NeteaseError(f"Unable to read client cookie key from {prefs_path}: {exc}") from exc
    if encrypted_key[:5] != b"DPAPI":
        raise NeteaseError("Unsupported os_crypt key format in LocalPrefs.json")
    try:
        key = win32crypt.CryptUnprotectData(encrypted_key[5:], None, None, None, 0)[1]
    except Exception as exc:
        raise NeteaseError(f"DPAPI key decryption failed: {exc}") from exc

    DEFAULT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp_db = DEFAULT_CACHE_DIR / "ncm_cookies_copy.db"
    try:
        shutil.copy2(cookies_path, tmp_db)
    except OSError as exc:
        raise NeteaseError(
            f"Unable to copy the client cookie database ({cookies_path}). "
            "Close the NetEase client and try again, or pass another --client-root."
        ) from exc
    try:
        con = sqlite3.connect(str(tmp_db))
        try:
            rows = con.execute(
                "select host_key, name, encrypted_value from cookies "
                "where host_key like '%music.163.com'"
            ).fetchall()
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise NeteaseError(f"Unable to read the client cookie database: {exc}") from exc
    finally:
        try:
            tmp_db.unlink()
        except OSError:
            pass

    cookies: Dict[str, str] = {}
    preferred = {"MUSIC_U", "__csrf", "deviceId", "NMTID", "clientSign", "os", "osver", "appver"}
    for _host, name, enc in rows:
        try:
            if enc[:3] in (b"v10", b"v11"):
                plain = AESGCM(key).decrypt(enc[3:15], enc[15:], None)
            else:
                plain = enc
            value = plain.decode("utf-8", "ignore")
        except Exception:
            continue
        if name not in cookies or name in preferred:
            cookies[name] = value
    if not cookies.get("MUSIC_U"):
        raise NeteaseError("MUSIC_U not found in local client cookies; please log in to the client first.")
    return cookies


def load_env_cookies() -> Dict[str, str]:
    raw = os.environ.get("NETEASE_COOKIE", "").strip()
    if raw:
        return parse_cookie_string(raw)
    music_u = os.environ.get("NETEASE_MUSIC_U", "").strip()
    if music_u:
        cookies = {"MUSIC_U": music_u}
        csrf = os.environ.get("NETEASE_CSRF", "").strip()
        if csrf:
            cookies["__csrf"] = csrf
        return cookies
    return {}


def load_cache_cookies(cache_path: Optional[str] = None) -> Dict[str, str]:
    path = Path(cache_path) if cache_path else DEFAULT_SESSION_PATH
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("cookies"), dict):
            return {str(k): str(v) for k, v in data["cookies"].items() if k and v is not None}
    except Exception:
        pass
    return {}


def save_cache_cookies(cookies: Dict[str, str], cache_path: Optional[str] = None) -> Path:
    path = Path(cache_path) if cache_path else DEFAULT_SESSION_PATH
    atomic_write_text(
        path,
        json.dumps({"cookies": cookies, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=2),
        sensitive=True,
    )
    return path


def resolve_session(
    cookie_source: str = "auto",
    cache_path: Optional[str] = None,
    client_root: Optional[str] = None,
) -> Tuple[requests.Session, str]:
    """Build an authenticated session.

    cookie_source: auto | env | cache | client
    Returns (session, source_description). Raises NeteaseError when no usable
    MUSIC_U cookie can be found.
    """
    def _validate(cookies: Dict[str, str]) -> Optional[Dict[str, str]]:
        if not cookies:
            return None
        if not cookies.get("MUSIC_U"):
            return None
        return cookies

    def _from_env() -> Optional[Tuple[requests.Session, str]]:
        cookies = _validate(load_env_cookies())
        return (session_from_cookies(cookies), "env") if cookies else None

    def _from_cache() -> Optional[Tuple[requests.Session, str]]:
        cookies = _validate(load_cache_cookies(cache_path))
        return (session_from_cookies(cookies), "cache") if cookies else None

    def _from_client() -> Optional[Tuple[requests.Session, str]]:
        try:
            cookies = _validate(export_client_cookies(client_root))
            return (session_from_cookies(cookies), "netease_client") if cookies else None
        except NeteaseError:
            return None

    loaders = {
        "auto": [_from_env, _from_cache, _from_client],
        "env": [_from_env],
        "cache": [_from_cache],
        "client": [_from_client],
    }.get(cookie_source)
    if loaders is None:
        raise ValueError(f"Unsupported cookie source: {cookie_source}")
    for loader in loaders:
        got = loader()
        if got:
            return got
    raise NeteaseError(
        "No usable NetEase login session found (missing MUSIC_U). Log in to the "
        "NetEase desktop client, or set NETEASE_COOKIE='MUSIC_U=...; __csrf=...'."
    )


# ---------------------------------------------------------------------------
# Public read APIs
# ---------------------------------------------------------------------------
def search_songs(keyword: str, limit: int = 10, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    keyword = (keyword or "").strip()
    if not keyword:
        return []
    limit = max(1, min(int(limit), 50))
    data = _get_json(
        f"{BASE}/api/search/get/web",
        {"s": keyword, "type": 1, "limit": limit, "offset": 0},
        session,
    )
    return (data.get("result") or {}).get("songs") or []


def search_artists(keyword: str, limit: int = 5, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    keyword = (keyword or "").strip()
    if not keyword:
        return []
    limit = max(1, min(int(limit), 50))
    data = _get_json(
        f"{BASE}/api/search/get/web",
        {"s": keyword, "type": 100, "limit": limit, "offset": 0},
        session,
    )
    return (data.get("result") or {}).get("artists") or []


def artist_hot_songs(artist_id: int, limit: int = 30, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    if not artist_id or int(artist_id) <= 0:
        return []
    limit = max(1, min(int(limit), 100))
    data = _get_json(f"{BASE}/api/v1/artist/{int(artist_id)}", session=session)
    return (data.get("hotSongs") or [])[:limit]


def playlist_detail(playlist_id: int, session: Optional[requests.Session] = None) -> Dict[str, Any]:
    if not playlist_id or int(playlist_id) <= 0:
        raise NeteaseError("playlist_id must be a positive integer")
    data = _get_json(f"{BASE}/api/v6/playlist/detail", {"id": int(playlist_id), "n": 1000}, session)
    return data.get("playlist") or {}


def get_account(session: requests.Session) -> Optional[Dict[str, Any]]:
    try:
        data = _get_json(f"{BASE}/api/nuser/account/get", session=session)
        profile = data.get("profile") or None
        return profile if isinstance(profile, dict) and profile.get("userId") else None
    except Exception:
        return None


def simplify_song(song: Dict[str, Any]) -> Dict[str, Any]:
    artists = song.get("ar") or song.get("artists") or []
    album = song.get("al") or song.get("album") or {}
    return {
        "id": song.get("id"),
        "name": song.get("name"),
        "artist": "/".join(str(a.get("name", "")) for a in artists),
        "album": album.get("name"),
        "duration_ms": song.get("dt") or song.get("duration"),
    }


# ---------------------------------------------------------------------------
# Track resolution
# ---------------------------------------------------------------------------
_NOISE_WORDS = ("live", "现场", "remix", "伴奏", "纯音乐", "cover", "翻唱", "dj", "片段", "demo")


def _norm(text: str) -> str:
    return re.sub(r"[\s（）()\[\]【】\-_/\\!！?？.,，、&·'\"“”‘’]", "", (text or "").lower())


def _has_noise(text: str) -> bool:
    lowered = (text or "").lower()
    return any(word in lowered for word in _NOISE_WORDS)


def resolve_track(
    title: str,
    artist: str = "",
    aliases: Optional[Iterable[str]] = None,
    session: Optional[requests.Session] = None,
    limit: int = 8,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """Search NetEase and choose the best matching track.

    Returns (best_match, candidates). ``best_match`` has keys id, name, artist,
    album, duration_ms, score. Returns (None, candidates) when no match exists.
    """
    title = (title or "").strip()
    artist = (artist or "").strip()
    if not title:
        return None, []
    artist_terms = [str(t).strip() for t in ([artist] + list(aliases or [])) if str(t or "").strip()]
    query = f"{title} {artist_terms[0]}".strip() if artist_terms else title
    try:
        raw_candidates = search_songs(query, limit=max(1, min(int(limit), 20)), session=session)
    except NeteaseError:
        raise
    simplified = [simplify_song(song) for song in raw_candidates if isinstance(song, dict)]

    requested_title = _norm(title)
    requested_noise = _has_noise(title)
    scored: List[Dict[str, Any]] = []
    for index, candidate in enumerate(simplified):
        candidate_artist = candidate.get("artist", "")
        if artist_terms:
            artist_hit = any(_norm(term).lower() in _norm(candidate_artist).lower() for term in artist_terms)
            if not artist_hit:
                continue
        else:
            # Without an artist hint require an exact-ish title match.
            if requested_title not in _norm(candidate.get("name", "")):
                continue
        candidate_title = _norm(candidate.get("name", ""))
        score = 0.0
        if candidate_title == requested_title:
            score += 60
        elif requested_title in candidate_title or candidate_title in requested_title:
            score += 35
        else:
            score += 5
        score += 40 if artist_terms else 20
        candidate_noise = _has_noise(candidate.get("name", ""))
        if candidate_noise and not requested_noise:
            score -= 25
        if requested_noise and candidate_noise:
            score += 8
        score -= index * 0.5
        item = dict(candidate)
        item["score"] = round(score, 1)
        scored.append(item)

    scored.sort(key=lambda item: item["score"], reverse=True)
    best = scored[0] if scored and scored[0]["score"] > 0 else None
    return best, simplified


def resolve_song_list(
    songs: Sequence[Dict[str, Any]],
    session: Optional[requests.Session] = None,
    sleep_seconds: float = 0.25,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Resolve a list of {artist, title, ...} dicts to NetEase tracks.

    Returns (resolved, unresolved, duplicates). One failed lookup never aborts
    the rest of the list.
    """
    resolved: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []
    duplicates: List[Dict[str, Any]] = []
    seen_ids = set()
    for raw_item in songs:
        if not isinstance(raw_item, dict):
            unresolved.append({"item": raw_item, "reason": "entry is not an object"})
            continue
        item = dict(raw_item)
        title = item.get("title") or item.get("name")
        artist = item.get("artist") or ""
        if not title or not str(title).strip():
            unresolved.append({**item, "reason": "missing title"})
            continue
        try:
            best, candidates = resolve_track(title, artist, aliases=item.get("aliases"), session=session)
        except Exception as exc:
            unresolved.append({**item, "reason": f"lookup failed: {exc}"})
            continue
        if not best:
            unresolved.append({**item, "reason": "no matching track", "candidates": candidates[:3]})
            continue
        if best["id"] in seen_ids:
            duplicates.append({**item, "duplicate_of": best["id"], "matched_title": best.get("name")})
            continue
        seen_ids.add(best["id"])
        row = dict(item)
        row.update(
            {
                "id": best["id"],
                "matched_title": best["name"],
                "matched_artist": best["artist"],
                "album": best.get("album"),
                "match_score": best.get("score"),
            }
        )
        resolved.append(row)
        if sleep_seconds:
            time.sleep(sleep_seconds)
    return resolved, unresolved, duplicates


# ---------------------------------------------------------------------------
# Write APIs (require logged-in session)
# ---------------------------------------------------------------------------
def _require_csrf(session: requests.Session) -> str:
    csrf = session.cookies.get("__csrf", "")
    if not csrf:
        raise NeteaseError(
            "Missing __csrf cookie. Export the session from the desktop client or "
            "include __csrf in NETEASE_COOKIE."
        )
    return csrf


def create_playlist(session: requests.Session, name: str, description: str = "", privacy: str = "0") -> int:
    name = (name or "").strip()
    if not name:
        raise NeteaseError("Playlist name must not be empty.")
    description = (description or "").strip()
    privacy = str(privacy)
    if privacy not in ("0", "10"):
        raise NeteaseError("privacy must be '0' (public) or '10' (private).")
    csrf = _require_csrf(session)
    payload = weapi(
        {
            "name": name,
            "privacy": privacy,
            "type": "NORMAL",
            "description": description,
            "csrf_token": csrf,
        }
    )
    data = _request_json(
        "POST",
        f"{BASE}/weapi/playlist/create?csrf_token={csrf}",
        data=payload,
        session=session,
        timeout=25,
        retries=1,
    )
    if data.get("code") != 200:
        raise NeteaseError(f"create playlist failed: {data}")
    playlist = data.get("playlist") or {}
    playlist_id = playlist.get("id") or data.get("id")
    if not playlist_id:
        raise NeteaseError(f"no playlist id returned: {data}")
    return int(playlist_id)


def add_tracks_to_playlist(
    session: requests.Session,
    playlist_id: int,
    track_ids: Sequence[int],
    batch_size: int = DEFAULT_BATCH_SIZE,
    sleep_seconds: float = 1.2,
) -> int:
    """Add tracks in batches. Raises PlaylistAddError with partial-progress info."""
    csrf = _require_csrf(session)
    ids: List[int] = []
    seen = set()
    for raw in track_ids:
        track_id = int(raw)
        if track_id > 0 and track_id not in seen:
            seen.add(track_id)
            ids.append(track_id)
    if not ids:
        return 0
    batch_size = max(1, min(int(batch_size), 100))
    added = 0
    for start in range(0, len(ids), batch_size):
        batch = ids[start : start + batch_size]
        payload = weapi(
            {
                "op": "add",
                "pid": int(playlist_id),
                "trackIds": json.dumps(batch),
                "csrf_token": csrf,
            }
        )
        try:
            data = _request_json(
                "POST",
                f"{BASE}/weapi/playlist/manipulate/tracks?csrf_token={csrf}",
                data=payload,
                session=session,
                timeout=35,
                retries=1,
            )
        except NeteaseError as exc:
            raise PlaylistAddError(
                f"add tracks failed at batch {start // batch_size + 1}: {exc}",
                playlist_id=playlist_id,
                added=added,
                failed_ids=batch,
            ) from exc
        if data.get("code") != 200:
            raise PlaylistAddError(
                f"add tracks failed at batch {start // batch_size + 1}: {data}",
                playlist_id=playlist_id,
                added=added,
                failed_ids=batch,
            )
        added += len(batch)
        if sleep_seconds:
            time.sleep(sleep_seconds)
    return added
