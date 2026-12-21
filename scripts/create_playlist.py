#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Create a NetEase Cloud Music playlist from a resolved track list.

Safety: without ``--yes`` this script only prints a dry-run summary and does
NOT touch the NetEase account. Run with ``--yes`` only after the user has
explicitly confirmed the final track list.

Usage:
  python create_playlist.py --input resolved.json                    # dry run
  python create_playlist.py --input resolved.json --yes              # create
  python create_playlist.py --input resolved.json --yes --playlist-id <id>
                                                                     # resume missing
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netease_common as nc  # noqa: E402


def _emit(payload: Dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _load_tracks(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise ValueError(f"input file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"invalid input JSON: {exc}") from exc
    if isinstance(data, list):
        data = {"songs": data}
    if not isinstance(data, dict):
        raise ValueError("input must be a JSON object or list")
    return data


def _collect_ids(tracks: List[Dict[str, Any]]) -> Tuple[List[int], List[Dict[str, Any]]]:
    invalid: List[Dict[str, Any]] = []
    ids: List[int] = []
    seen = set()
    for track in tracks:
        raw_id = track.get("id")
        if raw_id is None:
            invalid.append(track)
            continue
        try:
            track_id = int(raw_id)
        except (TypeError, ValueError):
            invalid.append(track)
            continue
        if track_id <= 0:
            invalid.append(track)
            continue
        if track_id not in seen:
            seen.add(track_id)
            ids.append(track_id)
    return ids, invalid


def _verify(session, playlist_id: int, ids: List[int], account: Dict[str, Any], source: str, privacy: str, resumed: bool) -> Dict[str, Any]:
    pl = nc.playlist_detail(playlist_id, session=session)
    actual_ids = [t.get("id") for t in (pl.get("tracks") or []) if t.get("id")]
    track_count = pl.get("trackCount")
    actual_count = int(track_count) if isinstance(track_count, int) else len(actual_ids)
    missing_ids = sorted(set(ids) - set(actual_ids)) if actual_ids else []
    result = {
        "success": True,
        "playlist_id": playlist_id,
        "name": pl.get("name") or "",
        "description": pl.get("description") or "",
        "link": f"https://music.163.com/#/playlist?id={playlist_id}",
        "creator": (pl.get("creator") or {}).get("nickname") or account.get("nickname"),
        "auth_source": source,
        "expected_count": len(ids),
        "actual_count": actual_count,
        "missing_ids": missing_ids,
        "privacy": privacy,
        "resumed": resumed,
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a NetEase playlist from resolved songs.")
    parser.add_argument("--input", required=True, help="resolved JSON file (songs must contain id)")
    parser.add_argument("--name", default=None, help="override playlist name")
    parser.add_argument("--description", default=None, help="override playlist description")
    parser.add_argument("--privacy", choices=["public", "private"], default="public")
    parser.add_argument("--cookie-source", choices=["auto", "env", "cache", "client"], default="auto")
    parser.add_argument("--cache", default=None, help="path to cached cookie JSON")
    parser.add_argument("--client-root", default=None, help="NetEase client data directory")
    parser.add_argument("--result-out", default=None, help="write creation result JSON here")
    parser.add_argument("--yes", action="store_true", help="actually write to NetEase (default: dry run)")
    parser.add_argument("--skip-missing", action="store_true", help="skip songs without a resolved id")
    parser.add_argument(
        "--playlist-id",
        type=int,
        default=None,
        help="resume mode: do not create a new playlist, add missing tracks to this existing playlist",
    )
    args = parser.parse_args()

    result_out = Path(args.result_out) if args.result_out else None

    try:
        data = _load_tracks(Path(args.input))
    except ValueError as exc:
        _emit({"success": False, "error": str(exc)})
        return 1

    songs = data.get("songs")
    if not isinstance(songs, list) or not songs:
        _emit({"success": False, "error": "input JSON has no 'songs' list"})
        return 1

    name = (args.name if args.name is not None else data.get("name") or "").strip()
    description = (args.description if args.description is not None else data.get("description") or "").strip()
    tracks = [s for s in songs if isinstance(s, dict)]
    if len(tracks) != len(songs):
        _emit({"success": False, "error": "every entry in 'songs' must be an object"})
        return 1

    missing = [s for s in tracks if s.get("id") is None]
    if missing and not args.skip_missing:
        _emit(
            {
                "success": False,
                "error": "input contains unresolved songs",
                "missing": [{"artist": s.get("artist"), "title": s.get("title")} for s in missing],
                "hint": "resolve them first or pass --skip-missing",
            }
        )
        return 1
    tracks = [s for s in tracks if s.get("id") is not None]

    ids, invalid = _collect_ids(tracks)
    if invalid:
        _emit(
            {
                "success": False,
                "error": "input contains invalid song ids",
                "invalid": [{"artist": s.get("artist"), "title": s.get("title"), "id": s.get("id")} for s in invalid],
            }
        )
        return 1

    if args.playlist_id is None and not name:
        _emit({"success": False, "error": "playlist name is empty; pass --name"})
        return 1
    if not ids:
        _emit({"success": False, "error": "no tracks to add"})
        return 1

    preview = {
        "dry_run": not args.yes,
        "resume_playlist_id": args.playlist_id,
        "name": name,
        "description": description,
        "privacy": args.privacy,
        "track_count": len(ids),
        "first_tracks": [
            {"artist": s.get("matched_artist") or s.get("artist"), "title": s.get("matched_title") or s.get("title")}
            for s in tracks[:5]
        ],
        "last_tracks": [
            {"artist": s.get("matched_artist") or s.get("artist"), "title": s.get("matched_title") or s.get("title")}
            for s in tracks[-3:]
        ],
    }
    if not args.yes:
        _emit(preview)
        print(
            "\n[dry-run] No playlist was created. Show this summary to the user and re-run with "
            "--yes only after explicit confirmation.",
            file=sys.stderr,
        )
        return 0

    try:
        session, source = nc.resolve_session(
            cookie_source=args.cookie_source,
            cache_path=args.cache,
            client_root=args.client_root,
        )
    except Exception as exc:
        _emit({"success": False, "error": str(exc)})
        return 1

    account = nc.get_account(session)
    if not account:
        _emit({"success": False, "error": "invalid login session; log in to NetEase or refresh NETEASE_COOKIE"})
        return 1

    privacy = "0" if args.privacy == "public" else "10"
    playlist_id = args.playlist_id
    resumed = playlist_id is not None
    ids_to_add = ids
    try:
        if resumed:
            existing = nc.playlist_detail(int(playlist_id), session=session)
            existing_ids = {t.get("id") for t in (existing.get("tracks") or [])}
            ids_to_add = [track_id for track_id in ids if track_id not in existing_ids]
            name = name or existing.get("name") or ""
            description = description or existing.get("description") or ""
        else:
            playlist_id = nc.create_playlist(session, name=name, description=description, privacy=privacy)

        if ids_to_add:
            nc.add_tracks_to_playlist(session, int(playlist_id), ids_to_add)
        result = _verify(session, int(playlist_id), ids, account, source, privacy, resumed)
    except nc.PlaylistAddError as exc:
        partial = {
            "success": False,
            "error": str(exc),
            "playlist_id": exc.playlist_id,
            "added_count": exc.added,
            "failed_ids": exc.failed_ids,
            "link": f"https://music.163.com/#/playlist?id={exc.playlist_id}",
            "hint": "Playlist was already created. Fix the issue and resume with: "
            f"--playlist-id {exc.playlist_id} --yes",
        }
        if result_out:
            nc.atomic_write_text(result_out, json.dumps(partial, ensure_ascii=False, indent=2))
        _emit(partial)
        return 2
    except Exception as exc:
        partial = {"success": False, "error": str(exc), "playlist_id": playlist_id}
        if playlist_id:
            partial["link"] = f"https://music.163.com/#/playlist?id={playlist_id}"
            partial["hint"] = (
                "If the playlist exists, resume with: "
                f"--playlist-id {playlist_id} --yes"
            )
        if result_out:
            nc.atomic_write_text(result_out, json.dumps(partial, ensure_ascii=False, indent=2))
        _emit(partial)
        return 1

    if result["missing_ids"]:
        result["warning"] = "some tracks are missing; resume with --playlist-id to retry"
    elif result["actual_count"] != len(ids):
        result["warning"] = "track count mismatch; inspect the playlist or resume with --playlist-id"
    if result_out:
        nc.atomic_write_text(result_out, json.dumps(result, ensure_ascii=False, indent=2))
    _emit(result)
    return 0 if not result.get("warning") else 2


if __name__ == "__main__":
    raise SystemExit(main())
