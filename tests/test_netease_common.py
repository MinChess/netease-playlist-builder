#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for the netease-playlist-builder helper library (no network needed)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
import netease_common as nc  # noqa: E402


class CookieTests(unittest.TestCase):
    def test_parse_cookie_string(self):
        cookies = nc.parse_cookie_string(" MUSIC_U = abc ; __csrf=def;  bad ; empty=")
        self.assertEqual(cookies, {"MUSIC_U": "abc", "__csrf": "def", "empty": ""})

    def test_weapi_shape(self):
        payload = nc.weapi({"name": "test", "privacy": "0"})
        self.assertIn("params", payload)
        self.assertIn("encSecKey", payload)
        self.assertEqual(len(payload["encSecKey"]), 256)
        self.assertTrue(payload["params"])

    def test_resolve_session_env(self):
        with mock.patch.dict(os.environ, {"NETEASE_MUSIC_U": "token", "NETEASE_CSRF": "csrf"}, clear=False):
            session, source = nc.resolve_session("env")
            self.assertEqual(source, "env")
            self.assertEqual(session.cookies.get("MUSIC_U"), "token")
            self.assertEqual(session.cookies.get("__csrf"), "csrf")

    def test_resolve_session_env_missing_music_u(self):
        env = {k: v for k, v in os.environ.items() if k not in ("NETEASE_COOKIE", "NETEASE_MUSIC_U", "NETEASE_CSRF")}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(nc.NeteaseError):
                nc.resolve_session("env")


class ResolveTests(unittest.TestCase):
    FAKE_SONGS = [
        {"id": 1, "name": "Song A (Live)", "ar": [{"name": "Artist A"}], "al": {"name": "Live"}, "dt": 1000},
        {"id": 2, "name": "Song A", "ar": [{"name": "Artist A"}], "al": {"name": "Studio"}, "dt": 1000},
        {"id": 3, "name": "Song A", "ar": [{"name": "Someone Else"}], "al": {"name": "Other"}, "dt": 1000},
    ]

    def test_prefers_studio_and_matches_artist(self):
        with mock.patch.object(nc, "search_songs", return_value=self.FAKE_SONGS):
            best, candidates = nc.resolve_track("Song A", "Artist A")
        self.assertIsNotNone(best)
        self.assertEqual(best["id"], 2)
        self.assertEqual(len(candidates), 3)

    def test_skips_wrong_artist(self):
        with mock.patch.object(nc, "search_songs", return_value=[self.FAKE_SONGS[2]]):
            best, _ = nc.resolve_track("Song A", "Artist A")
        self.assertIsNone(best)

    def test_resolve_song_list_dedupes_and_isolates_errors(self):
        def fake_resolve(title, artist="", aliases=None, session=None, limit=8):
            if title == "boom":
                raise nc.NeteaseError("network down")
            if title == "missing":
                return None, []
            return {
                "id": 42 if title in ("dup1", "dup2") else 7,
                "name": title,
                "artist": artist,
                "album": "A",
                "score": 100,
            }, []

        songs = [
            {"artist": "A", "title": "ok"},
            {"artist": "A", "title": "boom"},
            {"artist": "A", "title": "missing"},
            {"artist": "A", "title": "dup1"},
            {"artist": "A", "title": "dup2"},
            {"artist": "A", "title": "   "},
        ]
        with mock.patch.object(nc, "resolve_track", side_effect=fake_resolve):
            resolved, unresolved, duplicates = nc.resolve_song_list(songs, sleep_seconds=0)
        self.assertEqual([x["title"] for x in resolved], ["ok", "dup1"])
        self.assertEqual(len(unresolved), 3)
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["title"], "dup2")


class FileTests(unittest.TestCase):
    def test_atomic_write_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "file.json"
            nc.atomic_write_text(target, '{"ok": true}')
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"ok": True})


class CliTests(unittest.TestCase):
    def test_create_playlist_dry_run_does_not_touch_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "resolved.json"
            plan.write_text(
                json.dumps(
                    {
                        "name": "Test Playlist",
                        "songs": [
                            {"artist": "A", "title": "One", "id": 1},
                            {"artist": "B", "title": "Two", "id": 2},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "create_playlist.py"), "--input", str(plan)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["track_count"], 2)

    def test_create_playlist_rejects_missing_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "resolved.json"
            plan.write_text(json.dumps({"name": "T", "songs": [{"artist": "A", "title": "One"}]}), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "create_playlist.py"), "--input", str(plan), "--yes"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("unresolved", result.stdout)


if __name__ == "__main__":
    unittest.main()
