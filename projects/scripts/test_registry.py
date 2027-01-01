#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 XONE and contributors.
"""Checks projects/scripts/registry.py on manifests made in a temp folder: python3 -m unittest discover -s projects/scripts"""

import copy
import hashlib
import json
import os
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


def run(*args, env=None):
    return subprocess.run([sys.executable, "-I", str(TOOL), *args], capture_output=True, text=True, encoding="utf-8",
                          env=None if env is None else {**os.environ, **env})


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
        # What XONE Studio itself leaves out (SampleProjectStore.ParseEntry / SafeUrl).
        self.bad(lambda m: m.update(preview="https://example.com/x.mp3"), "preview")
        self.bad(lambda m: m.update(cover="https://example.com/y.jpg"), "cover")
        self.bad(lambda m: m.update(preview=GOOD["preview"].replace("projects-1/", "projects-1/../x/")), "preview")
        self.bad(lambda m: a(m).update(url=a(m)["url"].replace("chieu-pho-cu-1.0.0.zip", "a\\b.zip")), "url")
        self.bad(lambda m: m.update(cover=GOOD["preview"].replace("projects-1/", "projects-1/../x/").replace(".mp3", ".jpg")), "cover")
        # Python's $ would take these with a "\n" at the end; the app wouldn't.
        self.bad(lambda m: a(m).update(root="chieu-pho-cu.xone\n"), "root")
        self.bad(lambda m: m.update(minAppVersion="0.1.0\n"), "minAppVersion")
        self.bad(lambda m: m.update(minAppVersion="0.1.1234567890"), "minAppVersion")
        self.bad(lambda m: m.update(minAppVersion="0.١.0"), "minAppVersion")
        self.bad(lambda m: a(m).update(files=10_001), "files")
        self.bad(lambda m: a(m).update(unpackedSize=4 * 1024 ** 3 + 1), "unpackedSize")

    def test_pages_preview_and_cover_accepted(self):
        m = copy.deepcopy(GOOD)
        m.update(preview="https://xonevn-ai.github.io/xone-studio-registry/projects/p.mp3",
                 cover="https://xonevn-ai.github.io/xone-studio-registry/projects/c.webp")
        r, _ = self.build(m)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_file_name_is_the_id(self):
        r, _ = self.build(GOOD, name="other")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("file name", r.stdout)


class Inspect(unittest.TestCase):
    def zip(self, entries):
        p = Path(tempfile.mkdtemp()) / "p.zip"
        with zipfile.ZipFile(p, "w") as z:
            for name, data in entries:
                # As given: ZipInfo would cut a NUL and, on Windows, turn "\" into "/".
                info = zipfile.ZipInfo("x/" if name.endswith("/") else "x")
                info.filename = name
                z.writestr(info, data)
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

    def refused(self, entries, expect):
        r = run("inspect", str(self.zip([("song.xone/project.json", "{}"), *entries])))
        self.assertNotEqual(r.returncode, 0, f"{entries}: accepted")
        self.assertIn(expect, r.stdout)

    def test_refused_as_the_app_does(self):
        # Each name XONE Studio's SampleProjectStore.Unsafe refuses after the download.
        for name in ["song.xone/a\\b.wav", "song.xone/a:b.wav", "song.xone/a\x00.wav", "song.xone//a.wav",
                     "song.xone/./a.wav", "song.xone/samples./a.wav", "song.xone/a.wav ", "song.xone/a.wav.",
                     "song.xone/CON", "song.xone/nul.txt", "song.xone/samples/Com1.wav", "song.xone/LPT¹.wav",
                     "song.xone/CONIN$", "song.xone/aux .wav", "song.xone/prn./x.wav",
                     "song.xone/what?.wav", "song.xone/a*.wav", "song.xone/a<b.wav", "song.xone/a|b.wav",
                     'song.xone/a"b.wav', "song.xone/a\x01.wav", "song.xone/CON\t", "song.xone/nul\n",
                     "song.xone"]:
            with self.subTest(name=name):
                self.refused([(name, "x")], "unsafe")

    def test_device_like_names_are_fine(self):
        r = run("inspect", str(self.zip([("song.xone/project.json", "{}"), ("song.xone/console.wav", "x"),
                                          ("song.xone/com10.wav", "x"), ("song.xone/CONINX.wav", "x")])))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_two_roots_refused(self):
        self.refused([("other.xone/a.wav", "x")], "one ASCII folder")

    def test_twice_refused(self):
        self.refused([("song.xone/a.wav", "x"), ("song.xone/A.WAV", "y")], "twice")

    def test_same_folder_twice_is_fine(self):
        r = run("inspect", str(self.zip([("song.xone/project.json", "{}"), ("song.xone/d/", ""), ("song.xone/d/", "")])))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_case_is_letter_by_letter(self):
        # One file to NTFS only when the letters match one for one: "ß" is not "ss".
        r = run("inspect", str(self.zip([("song.xone/project.json", "{}"), ("song.xone/strasse.wav", "x"),
                                          ("song.xone/straße.wav", "y")])))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_file_and_folder_refused(self):
        self.refused([("song.xone/a", "x"), ("song.xone/a/b.wav", "y")], "both a file and a folder")
        self.refused([("song.xone/a", "x"), ("song.xone/A/", "")], "both a file and a folder")

    def test_root_with_newline_refused(self):
        r = run("inspect", str(self.zip([("song.xone\n/project.json", "{}")])))
        self.assertNotEqual(r.returncode, 0, r.stdout)

    def test_lzma_and_encrypted_refused(self):
        p = Path(tempfile.mkdtemp()) / "p.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("song.xone/project.json", "{}")
            z.writestr("song.xone/a.wav", "x" * 100, compress_type=zipfile.ZIP_LZMA)
        r = run("inspect", str(p))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("compressed", r.stdout)
        p = self.zip([("song.xone/project.json", "{}"), ("song.xone/a.wav", "x")])
        data = bytearray(p.read_bytes())
        for sig, at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):   # general purpose flags, both headers
            i = data.rfind(sig)
            data[i + at] |= 1
        p.write_bytes(bytes(data))
        r = run("inspect", str(p))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("encrypted", r.stdout)

    def test_non_ascii_without_utf8_flag_refused(self):
        p = self.zip([("song.xone/project.json", "{}"), ("song.xone/XX.wav", "x")])
        # The same name, as UTF-8 bytes, with the UTF-8 flag left off: as an old zip tool writes it.
        p.write_bytes(p.read_bytes().replace(b"XX.wav", "é.wav".encode("utf-8")))
        r = run("inspect", str(p))
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("UTF-8", r.stdout)
        ok = self.zip([("song.xone/project.json", "{}"), ("song.xone/é.wav", "x")])   # flagged: fine
        self.assertEqual(run("inspect", str(ok)).returncode, 0)

    def test_empty_project_refused(self):
        r = run("inspect", str(self.zip([("song.xone/project.json", "")])))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unpackedSize is 0", r.stdout)

    def test_too_many_entries_refused(self):
        self.refused([(f"song.xone/d{i}/", "") for i in range(10_000)], "entries")

    def test_link_refused(self):
        p = self.zip([("song.xone/project.json", "{}")])
        with zipfile.ZipFile(p, "a") as z:
            info = zipfile.ZipInfo("song.xone/link")
            info.external_attr = (0o120777 << 16)
            z.writestr(info, "/etc/passwd")
        r = run("inspect", str(p))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("link", r.stdout)

    def test_no_project_refused(self):
        r = run("inspect", str(self.zip([("song.xone/a.wav", "x")])))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("project.json", r.stdout)


class Verify(unittest.TestCase):
    """verify: each project's newest zip, fetched (here from XONE_PROJECT_ASSETS), against its manifest."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.assets, self.packs = self.tmp / "assets", self.tmp / "packs"
        self.assets.mkdir()
        self.packs.mkdir()

    def project(self, pid, entries, **asset_changes):
        """A zip of entries in the assets folder, and a manifest for it (right unless asset_changes say otherwise)."""
        name = f"{pid}-1.0.0.zip"
        with zipfile.ZipFile(self.assets / name, "w", zipfile.ZIP_DEFLATED) as z:
            for n, data in entries:
                info = zipfile.ZipInfo("x")
                info.filename = n
                z.writestr(info, data)
        data = (self.assets / name).read_bytes()
        m = copy.deepcopy(GOOD)
        m["id"] = pid
        m["versions"][0]["asset"] = {
            "url": f"https://github.com/xonevn-ai/xone-studio-registry/releases/download/projects-1/{name}",
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "root": entries[0][0].split("/")[0],
            "files": sum(not n.endswith("/") for n, _ in entries),
            "unpackedSize": sum(len(d) for n, d in entries if not n.endswith("/")), **asset_changes}
        (self.packs / f"{pid}.json").write_text(json.dumps(m), encoding="utf-8")

    def verify(self, *ids):
        return run("verify", *ids, "--packs", str(self.packs), env={"XONE_PROJECT_ASSETS": str(self.assets)})

    SONG = [("song.xone/project.json", "{}"), ("song.xone/samples/a.wav", "xxxx")]

    def test_good_project_passes(self):
        self.project("good-song", self.SONG)
        r = self.verify("good-song")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("ok    good-song 1.0.0 (2 files", r.stdout)

    def test_each_mismatch_fails(self):
        cases = {"sha256": "b" * 64, "size": 10, "root": "other.xone", "files": 3, "unpackedSize": 99}
        for key, value in cases.items():
            with self.subTest(key=key):
                self.project("bad-song", self.SONG, **{key: value})
                r = self.verify("bad-song")
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(f"FAIL  bad-song 1.0.0: ", r.stdout)
                self.assertIn(f"{key} ", r.stdout)

    def test_zip_the_app_refuses_fails_even_when_the_manifest_matches(self):
        self.project("two-roots", [("a.xone/project.json", "{}"), ("b.xone/x.wav", "x")])
        r = self.verify("two-roots")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("one ASCII folder ending in .xone", r.stdout)

    def test_unknown_id_fails(self):
        self.project("good-song", self.SONG)
        r = self.verify("no-such-song")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("FAIL  no-such-song: no such project", r.stdout)

    def test_download_stops_past_the_manifest_size(self):
        # The real download path (urllib), with urlopen answering from memory: more bytes than the manifest says are
        # refused while downloading, not after; as many are written.
        import importlib.util, io, urllib.request
        spec = importlib.util.spec_from_file_location("registry_under_test", TOOL)
        reg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reg)
        served = []
        class Reply(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): self.close()
        def urlopen(req, timeout):
            served.append((req.full_url, timeout))
            return Reply(b"z" * (3 << 20))
        real, urllib.request.urlopen = urllib.request.urlopen, urlopen
        os.environ.pop("XONE_PROJECT_ASSETS", None)
        try:
            with self.assertRaises(reg.ZipRefused):
                reg._fetch("https://example.invalid/a.zip", self.tmp / "big.zip", (2 << 20) - 1)
            reg._fetch("https://example.invalid/b.zip", self.tmp / "ok.zip", 3 << 20)
        finally:
            urllib.request.urlopen = real
        self.assertEqual((self.tmp / "ok.zip").stat().st_size, 3 << 20)
        self.assertEqual([u for u, _ in served], ["https://example.invalid/a.zip", "https://example.invalid/b.zip"])

    def test_all_projects_checked_one_failure_doesnt_stop_the_rest(self):
        self.project("a-good-song", self.SONG)
        self.project("b-bad-song", self.SONG, files=9)
        self.project("c-good-song", self.SONG)
        r = self.verify()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual([l[:5] for l in r.stdout.splitlines()[:3]], ["ok   ", "FAIL ", "ok   "], r.stdout)
        self.assertIn("1 failure(s)", r.stdout)


if __name__ == "__main__":
    unittest.main()
