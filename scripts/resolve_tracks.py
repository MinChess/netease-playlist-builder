#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resolve an editable song list to real NetEase Cloud Music song IDs.

Input JSON (either an object or a bare list):
{
  "name": "playlist name",
  "description": "optional description",
  "songs": [
    {"section": "Day 1", "artist": "Artist A", "title": "Song A"},
    {"artist": "Artist B", "title": "Song B", "aliases": ["Alias B"]}
  ]
}

Output JSON adds ``id``, ``matched_title``, ``matched_artist``, ``album``,
``match_score`` to each resolved song and lists ``unresolved`` and
``duplicates`` for manual review.

Usage:
  python resolve_tracks.py --input plan.json --output resolved.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netease_common as nc  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve songs to NetEase track IDs.")
    parser.add_argument("--input", required=True, help="input JSON file")
    parser.add_argument("--output", required=True, help="output resolved JSON file")
    parser.add_argument("--sleep", type=float, default=0.25, help="delay between searches (seconds)")
    args = parser.parse_args()

    src = Path(args.input)
    if not src.exists():
        print(json.dumps({"error": f"input file not found: {src}"}, ensure_ascii=False, indent=2))
        return 1
    try:
        raw = json.loads(src.read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"error": f"invalid input JSON: {exc}"}, ensure_ascii=False, indent=2))
        return 1

    if isinstance(raw, list):
        meta: Dict[str, Any] = {"name": "", "description": "", "songs": raw}
    elif isinstance(raw, dict):
        meta = dict(raw)
    else:
        print(json.dumps({"error": "input JSON must be an object or a list"}, ensure_ascii=False, indent=2))
        return 1

    songs = meta.get("songs")
    if not isinstance(songs, list) or not songs:
        print(json.dumps({"error": "input JSON has no 'songs' list"}, ensure_ascii=False, indent=2))
        return 1

    try:
        resolved, unresolved, duplicates = nc.resolve_song_list(songs, sleep_seconds=max(0.0, args.sleep))
    except Exception as exc:
        print(json.dumps({"error": f"resolve failed: {exc}"}, ensure_ascii=False, indent=2))
        return 1

    out = dict(meta)
    out["songs"] = resolved
    out["unresolved"] = unresolved
    out["duplicates"] = duplicates
    out["total_resolved"] = len(resolved)
    out["total_unresolved"] = len(unresolved)
    out["total_duplicates"] = len(duplicates)

    dest = Path(args.output)
    nc.atomic_write_text(dest, json.dumps(out, ensure_ascii=False, indent=2))
    print(
        json.dumps(
            {
                "output": str(dest),
                "resolved": len(resolved),
                "unresolved": len(unresolved),
                "duplicates": len(duplicates),
                "unresolved_items": [
                    {"artist": x.get("artist"), "title": x.get("title"), "reason": x.get("reason")}
                    for x in unresolved
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not unresolved else 1


if __name__ == "__main__":
    raise SystemExit(main())
