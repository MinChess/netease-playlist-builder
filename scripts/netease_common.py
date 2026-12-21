#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared NetEase Cloud Music helpers for the netease-playlist-builder skill.

No third-party NetEase SDK is required. Uses public search / artist endpoints for
research and WEAPI endpoints (with the user's own logged-in session) for playlist
creation.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sqlite3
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

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Referer": "https://music.163.com/",
}

# NetEase WEAPI parameters (widely documented public constants).
_MODULUS = int(
    "00e0b509f6259df8642dbc35662901477df22677ec152b5ff68ace615bb7b725152b3ab17a876aea8a5aa76d2e417629ec4ee341f56135fccf695280104e0312ecbda92557c93870114af6c9d05c4f7f0c3685b7a46bee255932575cce10b424d813cfe4875d3e82047b97ddef52741d546b8e289dc6935b3ece0462db0a22b8e7",
    16,
)
_PUBKEY = 0x010001
_IV = b"0102030405060708"
_NONCE = b"0CoJUm6Qyw8W8jud"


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
# Cookies & sessions
# ---------------------------------------------------------------------------
def parse_cookie_string(raw: str) -> Dict[str, str]:
    """Parse ``k=v; k2=v2`` into a dict."""
    cookies: Dict[str, str] = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip()
            if k:
                cookies[k] = v.strip()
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
        if (path / "webapp91x64" / "Cookies").exists():
            return path
    return None


def export_client_cookies(client_root: Optional[str] = None) -> Dict[str, str]:
    """Decrypt NetEase PC client (Chromium CEF) cookies on Windows.

    Reads ``webapp91x64/Cookies`` + ``webapp91x64/LocalPrefs.json`` and decrypts
    Chromium v10/v11 values (AES-GCM key protected by Windows DPAPI).
    Returns a dict of ``*.music.163.com`` cookies including MUSIC_U and __csrf.
    """
    if os.name != "nt":
        raise RuntimeError(
            "Local client cookie export is only supported on Windows. "
            "Set NETEASE_COOKIE='MUSIC_U=...; __csrf=...' instead."
        )
    try:
        import win32crypt  # type: ignore
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Missing dependencies. Run: pip install pywin32 cryptography"
        ) from exc

    root = find_client_root(client_root)
    if root is None:
        raise RuntimeError(
            "NetEase Cloud Music client data not found. "
            "Pass --client-root or set NETEASE_CLIENT_ROOT."
        )

    profile_dir = root / "webapp91x64"
    prefs_path = profile_dir / "LocalPrefs.json"
    cookies_path = profile_dir / "Cookies"
    prefs = json.loads(prefs_path.read_text(encoding="utf-8"))
    encrypted_key = base64.b64decode(prefs["os_crypt"]["encrypted_key"])
    if encrypted_key[:5] != b"DPAPI":
        raise RuntimeError("Unsupported os_crypt key format in LocalPrefs.json")
    key = win32crypt.CryptUnprotectData(encrypted_key[5:], None, None, None, 0)[1]

    DEFAULT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp_db = DEFAULT_CACHE_DIR / "ncm_cookies_copy.db"
    shutil.copy2(cookies_path, tmp_db)
    try:
        con = sqlite3.connect(str(tmp_db))
        rows = con.execute(
            "select host_key, name, encrypted_value from cookies "
            "where host_key like '%music.163.com'"
        ).fetchall()
        con.close()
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
        raise RuntimeError("MUSIC_U not found in local client cookies; please log in to the client first.")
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
            return data["cookies"]
    except Exception:
        pass
    return {}


def save_cache_cookies(cookies: Dict[str, str], cache_path: Optional[str] = None) -> Path:
    path = Path(cache_path) if cache_path else DEFAULT_SESSION_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"cookies": cookies, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def resolve_session(
    cookie_source: str = "auto",
    cache_path: Optional[str] = None,
    client_root: Optional[str] = None,
) -> Tuple[requests.Session, str]:
    """Build an authenticated session.

    cookie_source: auto | env | cache | client
    Returns (session, source_description).
    """
    def _from_env() -> Optional[Tuple[requests.Session, str]]:
        cookies = load_env_cookies()
        return (session_from_cookies(cookies), "env") if cookies else None

    def _from_cache() -> Optional[Tuple[requests.Session, str]]:
        cookies = load_cache_cookies(cache_path)
        return (session_from_cookies(cookies), "cache") if cookies else None

    def _from_client() -> Optional[Tuple[requests.Session, str]]:
        try:
            cookies = export_client_cookies(client_root)
            return (session_from_cookies(cookies), "netease_client")
        except Exception:
            return None

    order = {
        "auto": [_from_env, _from_cache, _from_client],
        "env": [_from_env],
        "cache": [_from_cache],
        "client": [_from_client],
    }.get(cookie_source)
    if order is None:
        raise ValueError(f"Unsupported cookie source: {cookie_source}")
    for loader in order:
        got = loader()
        if got:
            return got
    raise RuntimeError(
        "未找到可用的网易云登录态。请先登录网易云 PC 客户端，或设置环境变量 "
        "NETEASE_COOKIE='MUSIC_U=...; __csrf=...'。"
    )


# ---------------------------------------------------------------------------
# Public read APIs
# ---------------------------------------------------------------------------
def _get_json(url: str, params: Optional[Dict[str, Any]] = None, session: Optional[requests.Session] = None, timeout: int = 20) -> Dict[str, Any]:
    s = session or requests.Session()
    if session is None:
        s.headers.update(DEFAULT_HEADERS)
    resp = s.get(url, params=params, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def search_songs(keyword: str, limit: int = 10, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    data = _get_json(
        f"{BASE}/api/search/get/web",
        {"s": keyword, "type": 1, "limit": limit, "offset": 0},
        session,
    )
    return (data.get("result") or {}).get("songs") or []


def search_artists(keyword: str, limit: int = 5, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    data = _get_json(
        f"{BASE}/api/search/get/web",
        {"s": keyword, "type": 100, "limit": limit, "offset": 0},
        session,
    )
    return (data.get("result") or {}).get("artists") or []


def artist_hot_songs(artist_id: int, limit: int = 30, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    data = _get_json(f"{BASE}/api/v1/artist/{artist_id}", session=session)
    return (data.get("hotSongs") or [])[:limit]


def playlist_detail(playlist_id: int, session: Optional[requests.Session] = None) -> Dict[str, Any]:
    data = _get_json(f"{BASE}/api/v6/playlist/detail", {"id": playlist_id, "n": 1000}, session)
    return data.get("playlist") or {}


def get_account(session: requests.Session) -> Optional[Dict[str, Any]]:
    try:
        data = _get_json(f"{BASE}/api/nuser/account/get", session=session)
        return data.get("profile") or None
    except Exception:
        return None


def simplify_song(song: Dict[str, Any]) -> Dict[str, Any]:
    artists = song.get("ar") or song.get("artists") or []
    album = song.get("al") or song.get("album") or {}
    return {
        "id": song.get("id"),
        "name": song.get("name"),
        "artist": "/".join(a.get("name", "") for a in artists),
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
    t = text.lower()
    return any(w in t for w in _NOISE_WORDS)


def resolve_track(
    title: str,
    artist: str,
    aliases: Optional[Iterable[str]] = None,
    session: Optional[requests.Session] = None,
    limit: int = 8,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """Search NetEase and choose the best matching track.

    Returns (best_match, candidates). ``best_match`` has keys id, name, artist,
    album, duration_ms, score. Returns (None, candidates) when no artist match.
    """
    artist_terms = [artist] + list(aliases or [])
    query = f"{title} {artist_terms[0]}".strip()
    raw_candidates = search_songs(query, limit=limit, session=session)
    simplified = [simplify_song(s) for s in raw_candidates]

    req_title_norm = _norm(title)
    req_noise = _has_noise(title)
    scored: List[Dict[str, Any]] = []
    for idx, cand in enumerate(simplified):
        cand_artist = cand.get("artist", "")
        artist_hit = any(_norm(term).lower() in _norm(cand_artist).lower() for term in artist_terms if term)
        if not artist_hit:
            continue
        cand_title_norm = _norm(cand.get("name", ""))
        score = 0.0
        if cand_title_norm == req_title_norm:
            score += 60
        elif req_title_norm in cand_title_norm or cand_title_norm in req_title_norm:
            score += 35
        else:
            score += 5
        score += 40  # artist matched
        cand_noise = _has_noise(cand.get("name", ""))
        if cand_noise and not req_noise:
            score -= 25
        if req_noise and cand_noise:
            score += 8
        score -= idx * 0.5
        item = dict(cand)
        item["score"] = round(score, 1)
        scored.append(item)

    scored.sort(key=lambda x: x["score"], reverse=True)
    best = scored[0] if scored and scored[0]["score"] > 0 else None
    return best, simplified


def resolve_song_list(
    songs: Sequence[Dict[str, Any]],
    session: Optional[requests.Session] = None,
    sleep_seconds: float = 0.25,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Resolve a list of {artist, title, ...} dicts to NetEase tracks."""
    resolved: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []
    seen_ids = set()
    for item in songs:
        title = item.get("title") or item.get("name")
        artist = item.get("artist") or ""
        if not title:
            unresolved.append({**item, "reason": "missing title"})
            continue
        best, candidates = resolve_track(title, artist, aliases=item.get("aliases"), session=session)
        if not best:
            unresolved.append({**item, "reason": "no artist match", "candidates": candidates[:3]})
            continue
        if best["id"] in seen_ids:
            # Duplicate (e.g. duet listed under two artists): keep first.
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
    return resolved, unresolved


# ---------------------------------------------------------------------------
# Write APIs (require logged-in session)
# ---------------------------------------------------------------------------
def create_playlist(session: requests.Session, name: str, description: str = "", privacy: str = "0") -> int:
    csrf = session.cookies.get("__csrf", "")
    payload = weapi(
        {
            "name": name,
            "privacy": privacy,
            "type": "NORMAL",
            "description": description,
            "csrf_token": csrf,
        }
    )
    resp = session.post(f"{BASE}/weapi/playlist/create?csrf_token={csrf}", data=payload, timeout=20)
    data = resp.json()
    if data.get("code") != 200:
        raise RuntimeError(f"create playlist failed: {data}")
    playlist = data.get("playlist") or {}
    pid = playlist.get("id") or data.get("id")
    if not pid:
        raise RuntimeError(f"no playlist id returned: {data}")
    return int(pid)


def add_tracks_to_playlist(
    session: requests.Session,
    playlist_id: int,
    track_ids: Sequence[int],
    batch_size: int = 50,
    sleep_seconds: float = 1.2,
) -> None:
    csrf = session.cookies.get("__csrf", "")
    ids = [int(x) for x in track_ids]
    for start in range(0, len(ids), batch_size):
        batch = ids[start : start + batch_size]
        payload = weapi(
            {
                "op": "add",
                "pid": playlist_id,
                "trackIds": json.dumps(batch),
                "csrf_token": csrf,
            }
        )
        resp = session.post(
            f"{BASE}/weapi/playlist/manipulate/tracks?csrf_token={csrf}",
            data=payload,
            timeout=30,
        )
        data = resp.json()
        if data.get("code") != 200:
            raise RuntimeError(f"add tracks failed at batch {start // batch_size + 1}: {data}")
        if sleep_seconds:
            time.sleep(sleep_seconds)
