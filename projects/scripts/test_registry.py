#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 XONE and contributors.
"""Checks projects/scripts/registry.py on manifests made in a temp folder: python3 -m unittest discover -s projects/scripts"""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "registry.py"

GOOD = {
    "id": "chieu-pho-cu",
    "title": {"en": "Old Street Afternoon", "vi": "Chiều Phố Cũ"},
    "artist": "XONE",
    "genre": "Pop ballad",
    "bpm": 76,
    "key": "G major",
    "description": {"en": "A ballad with eight stems.", "vi": "Một bài ballad tám stem."},
    "terms": {"en": "For learning and personal use; not for release.", "vi": "Để học và dùng cá nhân; không phát hành."},
    "preview": "https://github.com/xonevn-ai/xone-studio-registry/releases/download/projects-1/chieu-pho-cu.mp3",
    "minAppVersion": "0.1.0",
    "versions": [{"version": "1.0.0", "asset": {
        "url": "https://github.com/xonevn-ai/xone-studio-registry/releases/download/projects-1/chieu-pho-cu-1.0.0.zip",
        "sha256": "a" * 64, "size": 150_000_000, "root": "chieu-pho-cu.xone", "files": 12, "unpackedSize": 160_000_000}}],
}


def run(*args):
    return subprocess.run([sys.executable, "-I", str(TOOL), *args], capture_output=True, text=True, encoding="utf-8")


class Manifests(unittest.TestCase):
    def build(self, manifest, name=None):
        tmp = Path(tempfile.mkdtemp())
        packs = tmp / "packs"
        packs.mkdir()
        (packs / f"{name or manifest['id']}.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        return run("build", "--packs", str(packs), "--out", str(tmp / "out")), tmp / "out" / "index.json"

    def test_good_entry_builds(self):
        r, index = self.build(GOOD)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(index.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], 1)
        self.assertEqual([p["id"] for p in data["projects"]], ["chieu-pho-cu"])
        self.assertEqual(data["projects"][0]["title"]["vi"], "Chiều Phố Cũ")

    def test_empty_list_builds(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "packs").mkdir()
        r = run("build", "--packs", str(tmp / "packs"), "--out", str(tmp / "out"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads((tmp / "out" / "index.json").read_text(encoding="utf-8"))["projects"], [])

    def bad(self, change, expect):
        m = copy.deepcopy(GOOD)
        change(m)
        r, index = self.build(m)
        self.assertNotEqual(r.returncode, 0, f"{expect}: accepted")
        self.assertIn(expect, r.stdout)
        self.assertFalse(index.exists())

    def test_refused(self):
        a = lambda m: m["versions"][0]["asset"]
        self.bad(lambda m: a(m).update(sha256="A" * 64), "sha256")
        self.bad(lambda m: a(m).update(sha256="ab"), "sha256")
        self.bad(lambda m: a(m).update(url=a(m)["url"].replace("https://", "http://")), "url")
        self.bad(lambda m: a(m).update(url="https://example.com/x.zip"), "url")
        self.bad(lambda m: m.update(preview="http://example.com/x.mp3"), "preview")
        self.bad(lambda m: a(m).update(root="chiều-phố-cũ.xone"), "root")
        self.bad(lambda m: a(m).update(root="../x.xone"), "root")
        self.bad(lambda m: a(m).update(root="song"), "root")
        self.bad(lambda m: a(m).update(size=0), "size")
        self.bad(lambda m: m["title"].pop("vi"), "title")
        self.bad(lambda m: m.update(bpm=900), "bpm")
        self.bad(lambda m: m.update(key="Sol trưởng"), "key")
        self.bad(lambda m: m.update(minAppVersion="1.0"), "minAppVersion")
        self.bad(lambda m: m.update(extra=1), "unknown")
        self.bad(lambda m: m.pop("terms"), "terms")
        self.bad(lambda m: m.update(cover="http://x/y.png"), "cover")

    def test_file_name_is_the_id(self):
        r, _ = self.build(GOOD, name="other")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("file name", r.stdout)


class Inspect(unittest.TestCase):
    def zip(self, entries):
        p = Path(tempfile.mkdtemp()) / "p.zip"
        with zipfile.ZipFile(p, "w") as z:
            for name, data in entries:
                z.writestr(name, data)
        return p

    def test_good_zip(self):
        r = run("inspect", str(self.zip([("song.xone/project.json", "{}"), ("song.xone/samples/a.wav", "xx")])))
        self.assertEqual(r.returncode, 0, r.stdout)
        block = json.loads(r.stdout)
        self.assertEqual((block["root"], block["files"], block["unpackedSize"]), ("song.xone", 2, 4))

    def test_zip_slip_refused(self):
        r = run("inspect", str(self.zip([("song.xone/project.json", "{}"), ("../evil.txt", "x")])))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unsafe", r.stdout)


if __name__ == "__main__":
    unittest.main()
