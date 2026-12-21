#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export a reusable NetEase session cookie JSON from the logged-in PC client.

Windows only. The cookie file contains sensitive credentials: keep it in
``.cache/``, never commit it, and delete it after the task if not needed.

Usage:
  python export_client_cookie.py
  python export_client_cookie.py --out .cache/netease_session.json
  python export_client_cookie.py --client-root "C:\\Users\\me\\AppData\\Local\\Netease\\CloudMusic"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netease_common as nc  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Export NetEase client cookies (Windows).")
    parser.add_argument("--client-root", default=None, help="NetEase client data directory")
    parser.add_argument("--out", default=str(nc.DEFAULT_SESSION_PATH), help="output cookie JSON path")
    parser.add_argument("--check", action="store_true", help="verify session with account endpoint")
    args = parser.parse_args()

    try:
        cookies = nc.export_client_cookies(args.client_root)
    except Exception as exc:
        print(json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    out_path = Path(args.out)
    nc.atomic_write_text(
        out_path,
        json.dumps({"cookies": cookies, "source": "netease_client"}, ensure_ascii=False, indent=2),
        sensitive=True,
    )
    info = {
        "success": True,
        "output": str(out_path),
        "cookie_names": sorted(cookies.keys()),
        "has_music_u": bool(cookies.get("MUSIC_U")),
        "has_csrf": bool(cookies.get("__csrf")),
        "note": "Cookie file contains login credentials; do not commit it. Delete when no longer needed.",
    }
    if args.check:
        session = nc.session_from_cookies(cookies)
        profile = nc.get_account(session)
        info["verified"] = bool(profile)
        info["nickname"] = (profile or {}).get("nickname")
        if not profile:
            info["success"] = False
            info["error"] = "Cookie exported but the account endpoint rejected the session."
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
