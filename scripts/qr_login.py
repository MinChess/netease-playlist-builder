#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Experimental QR-code login for NetEase Cloud Music (no Open Platform API key).

NetEase may respond with code 8821 ("please switch login method or upgrade")
due to risk control. If that happens, use ``export_client_cookie.py`` (desktop
client already logged in) or set NETEASE_COOKIE from a browser login instead.

Usage:
  python qr_login.py --qr-out .cache/netease_login_qr.png
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import qrcode
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netease_common as nc  # noqa: E402

_AUTH_NAMES = {"MUSIC_U", "MUSIC_A_T", "MUSIC_R_T", "MUSIC_R_U", "__csrf", "__remember_me", "ntes_kaola_ad"}


def _emit(payload) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="QR login (experimental).")
    parser.add_argument("--qr-out", default=str(nc.DEFAULT_CACHE_DIR / "netease_login_qr.png"))
    parser.add_argument("--out", default=str(nc.DEFAULT_SESSION_PATH))
    parser.add_argument("--client-root", default=None)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()

    session = requests.Session()
    session.headers.update(nc.DEFAULT_HEADERS)
    try:
        fingerprint = {
            key: value
            for key, value in nc.export_client_cookies(args.client_root).items()
            if key not in _AUTH_NAMES
        }
        session.cookies.update(fingerprint)
    except Exception:
        fingerprint = {}

    try:
        response = session.get(f"{nc.BASE}/api/login/qrcode/unikey", params={"type": 1}, timeout=15)
        response.raise_for_status()
        unikey = response.json()["unikey"]
    except Exception as exc:
        _emit({"success": False, "error": f"unable to request a QR key: {exc}"})
        return 1

    qr_url = f"https://music.163.com/login?codekey={unikey}"
    qr_path = Path(args.qr_out)
    qr_path.parent.mkdir(parents=True, exist_ok=True)
    qr = qrcode.QRCode(version=None, box_size=8, border=4)
    qr.add_data(qr_url)
    qr.make(fit=True)
    qr.make_image(fill_color="black", back_color="white").save(qr_path)

    _emit(
        {
            "qr_image": str(qr_path),
            "fingerprint_cookies": sorted(fingerprint.keys()),
            "expires_in_seconds": max(30, int(args.timeout)),
            "status": "waiting_for_scan",
        }
    )

    deadline = time.time() + max(30, int(args.timeout))
    last = None
    while time.time() < deadline:
        try:
            poll = session.get(
                f"{nc.BASE}/api/login/qrcode/client/login",
                params={"type": 1, "key": unikey},
                timeout=15,
            )
            poll.raise_for_status()
            data = poll.json()
            code = data.get("code")
            if code != last:
                print(json.dumps({"code": code, "message": data.get("message", "")}, ensure_ascii=False), flush=True)
                last = code
            if code == 803:
                cookies = session.cookies.get_dict()
                if not cookies.get("MUSIC_U"):
                    _emit({"success": False, "error": "login reported success but MUSIC_U is missing"})
                    return 1
                nc.save_cache_cookies(cookies, args.out)
                profile = nc.get_account(session)
                _emit(
                    {
                        "success": True,
                        "session_saved": args.out,
                        "has_csrf": bool(cookies.get("__csrf")),
                        "nickname": (profile or {}).get("nickname"),
                    }
                )
                return 0
            if code == 800:
                _emit({"success": False, "error": "QR expired; run the command again"})
                return 2
            if code == 8821:
                _emit(
                    {
                        "success": False,
                        "error": "NetEase risk control returned 8821. Use export_client_cookie.py or NETEASE_COOKIE instead.",
                    }
                )
                return 4
        except Exception as exc:
            print(json.dumps({"poll_error": repr(exc)}, ensure_ascii=False), flush=True)
        time.sleep(2)
    _emit({"success": False, "error": "timeout"})
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
