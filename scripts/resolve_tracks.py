#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resolve an editable song list to real NetEase Cloud Music song IDs.

Input JSON (either an object or a bare list):
{
  "name": "playlist name",
  "description": "optional description",
  "songs": [
    {"section": "Day 1", "artist": "痛仰乐队", "title": "西湖"},
    {"artist": "王以太", "title": "目不转睛", "aliases": ["王闪火"]}
  ]
}

Output JSON adds ``id``, ``matched_title``, ``matched_artist``, ``album``,
``match_score`` to each resolved song and lists ``unresolved`` items for manual
fixing. Duplicate NetEase song IDs are removed (first occurrence wins).

Usage:
  python resolve_tracks.py --input plan.json --output resolved.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netease_common as nc  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve songs to NetEase track IDs.")
    parser.add_argument("--input", required=True, help="input JSON file")
    parser.add_argument("--output", required=True, help="output resolved JSON file")
    parser.add_argument("--sleep", type=float, default=0.25, help="delay between searches (seconds)")
    args = parser.parse_args()

    src = Path(args.input)
    raw = json.loads(src.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        meta: Dict[str, Any] = {"name": "", "description": "", "songs": raw}
    elif isinstance(raw, dict):
        meta = dict(raw)
    else:
        raise SystemExit("Input JSON must be an object or a list.")

    songs: List[Dict[str, Any]] = meta.get("songs") or []
    resolved, unresolved = nc.resolve_song_list(songs, sleep_seconds=args.sleep)
    out = dict(meta)
    out["songs"] = resolved
    out["unresolved"] = unresolved
    out["total_resolved"] = len(resolved)
    out["total_unresolved"] = len(unresolved)

    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(dest),
                "resolved": len(resolved),
                "unresolved": len(unresolved),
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
