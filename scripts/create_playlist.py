#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Create a NetEase Cloud Music playlist from a resolved track list.

Safety: without ``--yes`` this script only prints a dry-run summary and does
NOT touch the NetEase account. Run with ``--yes`` only after the user has
explicitly confirmed the final track list.

Usage:
  python create_playlist.py --input resolved.json            # dry run
  python create_playlist.py --input resolved.json --yes      # actually create
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netease_common as nc  # noqa: E402


def _load_tracks(path: Path) -> Dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        data = {"songs": data}
    if not isinstance(data, dict):
        raise SystemExit("Input must be a JSON object or list.")
    return data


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
    parser.add_argument("--yes", action="store_true", help="actually create the playlist (default: dry run)")
    parser.add_argument("--skip-missing", action="store_true", help="skip songs without a resolved id")
    args = parser.parse_args()

    data = _load_tracks(Path(args.input))
    name = args.name or data.get("name") or ""
    description = args.description if args.description is not None else (data.get("description") or "")

    songs: List[Dict[str, Any]] = data.get("songs") or []
    missing = [s for s in songs if not s.get("id")]
    if missing and not args.skip_missing:
        print(
            json.dumps(
                {
                    "error": "input contains unresolved songs",
                    "missing": [{"artist": s.get("artist"), "title": s.get("title")} for s in missing],
                    "hint": "resolve them first or pass --skip-missing",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    tracks = [s for s in songs if s.get("id")]

    ids: List[int] = []
    seen = set()
    for s in tracks:
        tid = int(s["id"])
        if tid not in seen:
            seen.add(tid)
            ids.append(tid)

    if not name:
        print(json.dumps({"error": "playlist name is empty; pass --name"}, ensure_ascii=False))
        return 1
    if not ids:
        print(json.dumps({"error": "no tracks to add"}, ensure_ascii=False))
        return 1

    preview = {
        "dry_run": not args.yes,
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
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        print("\n[dry-run] 未创建歌单；请先获得用户明确确认，再附加 --yes 执行。", file=sys.stderr)
        return 0

    try:
        session, source = nc.resolve_session(
            cookie_source=args.cookie_source,
            cache_path=args.cache,
            client_root=args.client_root,
        )
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    account = nc.get_account(session)
    if not account:
        print(json.dumps({"error": "登录态无效，请重新登录网易云客户端或更新 NETEASE_COOKIE"}, ensure_ascii=False, indent=2))
        return 1

    privacy = "0" if args.privacy == "public" else "10"
    try:
        pid = nc.create_playlist(session, name=name, description=description, privacy=privacy)
        nc.add_tracks_to_playlist(session, pid, ids)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    pl = nc.playlist_detail(pid, session=session)
    actual_ids = [t.get("id") for t in (pl.get("tracks") or [])]
    result = {
        "success": True,
        "playlist_id": pid,
        "name": pl.get("name") or name,
        "description": pl.get("description") or description,
        "link": f"https://music.163.com/#/playlist?id={pid}",
        "creator": (pl.get("creator") or {}).get("nickname") or account.get("nickname"),
        "auth_source": source,
        "expected_count": len(ids),
        "actual_count": len(actual_ids),
        "missing_ids": sorted(set(ids) - set(actual_ids)),
        "privacy": args.privacy,
    }
    if args.result_out:
        out_path = Path(args.result_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result["missing_ids"] and len(actual_ids) == len(ids) else 2


if __name__ == "__main__":
    raise SystemExit(main())
