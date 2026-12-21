#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Search NetEase Cloud Music for songs, artists, hot songs, and playlist details.

Examples:
  python search_netease.py song "West Lake Misero Faith" --limit 5
  python search_netease.py artist "Miserable Faith"
  python search_netease.py hot "Miserable Faith" --limit 20
  python search_netease.py playlist 18756069297
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netease_common as nc  # noqa: E402


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="Search NetEase Cloud Music (read-only).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_song = sub.add_parser("song", help="search songs by keyword")
    p_song.add_argument("keyword")
    p_song.add_argument("--limit", type=int, default=10)

    p_artist = sub.add_parser("artist", help="search artists by name")
    p_artist.add_argument("keyword")
    p_artist.add_argument("--limit", type=int, default=5)

    p_hot = sub.add_parser("hot", help="get an artist's hot songs")
    p_hot.add_argument("name")
    p_hot.add_argument("--artist-id", type=int, default=None)
    p_hot.add_argument("--limit", type=int, default=30)

    p_pl = sub.add_parser("playlist", help="get playlist detail")
    p_pl.add_argument("playlist_id", type=int)

    args = parser.parse_args()

    try:
        if args.cmd == "song":
            keyword = args.keyword.strip()
            if not keyword:
                _print({"error": "keyword must not be empty"})
                return 1
            songs = [nc.simplify_song(s) for s in nc.search_songs(keyword, limit=args.limit)]
            _print({"keyword": keyword, "count": len(songs), "songs": songs})
            return 0

        if args.cmd == "artist":
            keyword = args.keyword.strip()
            if not keyword:
                _print({"error": "keyword must not be empty"})
                return 1
            artists = nc.search_artists(keyword, limit=args.limit)
            out = [
                {
                    "id": a.get("id"),
                    "name": a.get("name"),
                    "alias": a.get("alias"),
                    "music_size": a.get("musicSize"),
                }
                for a in artists
            ]
            _print({"keyword": keyword, "count": len(out), "artists": out})
            return 0

        if args.cmd == "hot":
            artist_id = args.artist_id
            artist_name = args.name
            if not artist_id:
                found = nc.search_artists(args.name, limit=3)
                if not found:
                    _print({"error": "artist not found", "name": args.name})
                    return 1
                artist_id = found[0].get("id")
                artist_name = found[0].get("name") or args.name
            hot = [nc.simplify_song(s) for s in nc.artist_hot_songs(int(artist_id), limit=args.limit)]
            _print({"artist_id": artist_id, "artist": artist_name, "count": len(hot), "songs": hot})
            return 0

        if args.cmd == "playlist":
            pl = nc.playlist_detail(args.playlist_id)
            tracks = [nc.simplify_song(t) for t in (pl.get("tracks") or [])]
            _print(
                {
                    "id": pl.get("id") or args.playlist_id,
                    "name": pl.get("name"),
                    "track_count": pl.get("trackCount"),
                    "creator": (pl.get("creator") or {}).get("nickname"),
                    "tracks": tracks,
                }
            )
            return 0
    except Exception as exc:
        _print({"error": str(exc)})
        return 1

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
