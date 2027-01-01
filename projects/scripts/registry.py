#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 XONE and contributors.
"""XONE Studio sample projects tool (stdlib only).

A sample project is a real song from XONE's catalogue, as a XONE Studio project (song.xone/ with its
stems), zipped and attached to a GitHub release of xonevn-ai/xone-studio-registry: git can't hold
files over 100 MB, so only the manifest lives in projects/packs/<id>.json.

  validate [--packs DIR]             static checks on every manifest
  build [--out DIR] [--packs DIR]    write DIR/index.json (what XONE Studio reads)
  inspect FILE                       hash + list one zip and print a draft "asset" block
  verify [ID ...] [--packs DIR]      download each project's newest zip and check it against its manifest
                                     (size, sha256, the checks of inspect, root/files/unpackedSize)

verify reads an asset from XONE_PROJECT_ASSETS/<file name> instead of downloading it when that variable
names a folder (the tests do).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.request
import zipfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "packs"

SCHEMA_VERSION = 1
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}[a-z0-9]\Z")
SHA_RE = re.compile(r"^[0-9a-f]{64}\Z")
SEMVER_RE = re.compile(r"^[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}\Z")   # as SampleProjectSizes.Parse
# The project folder at the top of the zip: ASCII, so that it is the same name on every system and
# in every zip tool, and a XONE Studio project (.xone).
ROOT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.xone\Z")
# Large files live on this repository's releases: a release asset never changes under its URL.
ASSET_RE = re.compile(r"^https://github\.com/xonevn-ai/xone-studio-registry/releases/download/[^/?#\\]+/[^/?#\\]+\.zip\Z")
# XONE Studio shows a preview or cover only from this repository's releases or its Pages site
# (SampleProjectStore.SafeUrl); anywhere else it is left out of the list.
_OURS = r"^https://(github\.com/xonevn-ai/xone-studio-registry/releases/download/|xonevn-ai\.github\.io/xone-studio-registry/)"
# No "..": the app refuses a URL that climbs out of its folder.
PREVIEW_RE = re.compile(_OURS + r"(?!.*\.\.)[^\s?#\\]+\.mp3\Z")
COVER_RE = re.compile(_OURS + r"(?!.*\.\.)[^\s?#\\]+\.(jpg|jpeg|png|webp)\Z")
KEY_RE = re.compile(r"^[A-G](#|b)? (major|minor)\Z")
LANGS = ("en", "vi")
FIELDS = {"id", "title", "artist", "genre", "bpm", "key", "description", "terms", "preview", "cover",
          "minAppVersion", "versions"}
REQUIRED = FIELDS - {"cover"}
ASSET_FIELDS = {"url", "sha256", "size", "root", "files", "unpackedSize"}
# What one project may weigh: a song with its stems is ~150 MB; more than this is a mistake.
MAX_SIZE = 2 * 1024 ** 3
# The app's own limits (SampleProjectStore): a zip over them is refused after it has been downloaded.
MAX_UNPACKED = 4 * 1024 ** 3
MAX_ENTRIES = 10_000   # folders included
# Devices to Windows, as a file or folder name with or without an extension (ContentPaths.Reserved).
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(10)), *(f"LPT{i}" for i in range(10)),
            "COM¹", "COM²", "COM³", "LPT¹", "LPT²", "LPT³", "CONIN$", "CONOUT$"}


def load_manifests(packs: Path) -> list[tuple[Path, dict]]:
    out = []
    for p in sorted(packs.glob("*.json")):
        with p.open(encoding="utf-8") as f:
            out.append((p, json.load(f)))
    return out


def _text(m: dict, key: str, limit: int, err) -> None:
    v = m.get(key)
    if not isinstance(v, dict) or set(v) != set(LANGS):
        err(f"{key} must be {{\"en\": …, \"vi\": …}}")
        return
    for lang in LANGS:
        if not isinstance(v[lang], str) or not v[lang].strip():
            err(f"{key}.{lang} must be a non-empty text")
        elif len(v[lang]) > limit:
            err(f"{key}.{lang} must be at most {limit} characters")


def validate_manifest(path: Path, m: dict) -> list[str]:
    errs: list[str] = []

    def err(msg: str) -> None:
        errs.append(f"{path.name}: {msg}")

    if not isinstance(m, dict):
        return [f"{path.name}: must be a JSON object"]
    for key in sorted(REQUIRED):
        if key not in m:
            err(f"missing '{key}'")
    unknown = set(m) - FIELDS
    if unknown:
        err(f"unknown field(s) {sorted(unknown)}")
    if errs:
        return errs

    if not isinstance(m["id"], str) or not ID_RE.match(m["id"]):
        err(f"id '{m['id']}' must be lowercase letters, digits and dashes")
    elif path.stem != m["id"]:
        err(f"file name must be '{m['id']}.json'")
    _text(m, "title", 80, err)
    _text(m, "description", 300, err)
    _text(m, "terms", 600, err)
    for key, limit in (("artist", 80), ("genre", 40)):
        if not isinstance(m[key], str) or not m[key].strip() or len(m[key]) > limit:
            err(f"{key} must be a non-empty text of at most {limit} characters")
    if not (isinstance(m["bpm"], (int, float)) and not isinstance(m["bpm"], bool) and 20 <= m["bpm"] <= 400):
        err("bpm must be a number between 20 and 400")
    if not isinstance(m["key"], str) or not KEY_RE.match(m["key"]):
        err("key must read like 'G major' or 'F# minor'")
    if not isinstance(m["preview"], str) or not PREVIEW_RE.match(m["preview"]):
        err("preview must be an https URL of an .mp3")
    if "cover" in m and (not isinstance(m["cover"], str) or not COVER_RE.match(m["cover"])):
        err("cover must be an https URL of a .jpg, .png or .webp")
    if not isinstance(m["minAppVersion"], str) or not SEMVER_RE.match(m["minAppVersion"]):
        err("minAppVersion must be MAJOR.MINOR.PATCH")

    versions = m["versions"]
    if not isinstance(versions, list) or not versions:
        err("versions must be a non-empty list, newest first")
        return errs
    seen = set()
    for v in versions:
        ver = v.get("version") if isinstance(v, dict) else None
        if not isinstance(ver, str) or not SEMVER_RE.match(ver) or ver in seen:
            err(f"version '{ver}' must be MAJOR.MINOR.PATCH and appear once")
        seen.add(ver)
        a = v.get("asset") if isinstance(v, dict) else None
        if not isinstance(a, dict):
            err(f"{ver}: missing 'asset'")
            continue
        if set(v) - {"version", "asset"}:
            err(f"{ver}: unknown field(s) {sorted(set(v) - {'version', 'asset'})}")
        if set(a) != ASSET_FIELDS:
            err(f"{ver}: asset must have exactly {sorted(ASSET_FIELDS)}")
            continue
        if not isinstance(a["url"], str) or not ASSET_RE.match(a["url"]):
            err(f"{ver}: url must be a .zip attached to a release of xonevn-ai/xone-studio-registry")
        if not isinstance(a["sha256"], str) or not SHA_RE.match(a["sha256"]):
            err(f"{ver}: sha256 must be 64 lowercase hex chars")
        for key in ("size", "files", "unpackedSize"):
            if not isinstance(a[key], int) or isinstance(a[key], bool) or a[key] <= 0:
                err(f"{ver}: {key} must be a positive integer")
        if isinstance(a["size"], int) and a["size"] > MAX_SIZE:
            err(f"{ver}: size is over {MAX_SIZE} bytes")
        if isinstance(a["unpackedSize"], int) and a["unpackedSize"] > MAX_UNPACKED:
            err(f"{ver}: unpackedSize is over {MAX_UNPACKED} bytes")
        if isinstance(a["files"], int) and a["files"] > MAX_ENTRIES:
            err(f"{ver}: files is over {MAX_ENTRIES}")
        if not isinstance(a["root"], str) or not ROOT_RE.match(a["root"]):
            err(f"{ver}: root must be the project folder at the top of the zip, ASCII, ending in .xone")
    order = [tuple(int(x) for x in v["version"].split(".")) for v in versions
             if isinstance(v, dict) and isinstance(v.get("version"), str) and SEMVER_RE.match(v["version"])]
    if order != sorted(order, reverse=True):
        err("versions must be newest first")
    return errs


def validate_all(packs: Path) -> tuple[list[dict], list[str]]:
    manifests = load_manifests(packs)
    errs: list[str] = []
    ids = set()
    for path, m in manifests:
        errs += validate_manifest(path, m)
        if isinstance(m, dict):
            if m.get("id") in ids:
                errs.append(f"{path.name}: duplicate id")
            ids.add(m.get("id"))
    return [m for _, m in manifests], errs


def cmd_validate(args) -> int:
    packs, errs = validate_all(Path(args.packs))
    for e in errs:
        print("error:", e)
    print(f"{len(packs)} sample project(s), {len(errs)} error(s)")
    return 1 if errs else 0


def cmd_build(args) -> int:
    packs, errs = validate_all(Path(args.packs))
    for e in errs:
        print("error:", e)
    if errs:
        return 1
    packs.sort(key=lambda m: m["title"]["en"].lower())
    index = {
        "schema": SCHEMA_VERSION,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "projects": packs,
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "index.html").write_text(_html(packs), encoding="utf-8")
    print(f"wrote {out / 'index.json'} ({len(packs)} sample projects)")
    return 0


def _html(packs: list[dict]) -> str:
    rows = "\n".join(
        f"<tr><td>{escape(m['title']['en'])}</td><td>{escape(m['artist'])}</td><td>{escape(m['genre'])}</td>"
        f"<td>{m['bpm']}</td><td>{escape(m['key'])}</td>"
        f"<td>{m['versions'][0]['asset']['size'] / 1e6:.0f} MB</td></tr>"
        for m in packs) or "<tr><td colspan=6>None yet.</td></tr>"
    return ("<!doctype html><meta charset=utf-8><title>XONE Studio sample projects</title>"
            "<style>body{font:14px system-ui;margin:2em}td,th{padding:4px 10px;text-align:left}</style>"
            "<h1>XONE Studio sample projects</h1><p>Songs from XONE's catalogue as XONE Studio projects, "
            "downloaded from File ▸ Sample projects. Machine-readable: <a href='index.json'>index.json</a>.</p>"
            f"<table><tr><th>Song</th><th>Artist</th><th>Genre</th><th>BPM</th><th>Key</th><th>Download</th></tr>{rows}</table>\n")


def _unsafe(name: str, prefix: str) -> str | None:
    """Why XONE Studio would refuse a zip entry's name (SampleProjectStore.Unsafe), or None."""
    if not name.startswith(prefix):
        return f"not under {prefix}"
    if "\\" in name or ":" in name or "\0" in name:
        return "backslash, colon or NUL in the name"
    # Not in a file name on Windows: the app's unpacking fails there, with an error of the system's.
    if any(c in '<>"|?*' or ord(c) < 32 for c in name):
        return "a character Windows doesn't take in a file name (<>\"|?* or a control character)"
    for part in name.rstrip("/").split("/"):
        if part in ("", ".", ".."):
            return "empty, '.' or '..' part"
        if part.endswith((".", " ")):
            return "a part ends in '.' or a space (Windows drops it)"
        if part.split(".", 1)[0].rstrip(" ").upper() in RESERVED:
            return f"'{part}' is a device name on Windows"
    return None


class ZipRefused(ValueError):
    """A zip XONE Studio would refuse, and why."""


def survey_zip(path: Path) -> dict:
    """Hashes a zip and checks it the way XONE Studio unpacks it: its asset block, or ZipRefused."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    files = unpacked = 0
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        # The name as stored: zipfile cuts it at a NUL and, on Windows, turns "\" into "/" (ZipInfo).
        names = [i.orig_filename for i in infos]
        for name in names:
            why = _unsafe(name, "")
            if why:
                raise ZipRefused(f"unsafe path {name!r}: {why}")
        roots = {n.split("/")[0] for n in names}
        if len(roots) != 1 or not ROOT_RE.match(next(iter(roots))):
            raise ZipRefused(f"the zip must hold one ASCII folder ending in .xone, not {sorted(roots)}")
        root = next(iter(roots))
        if len(infos) > MAX_ENTRIES:
            raise ZipRefused(f"{len(infos)} entries, folders included; XONE Studio takes at most {MAX_ENTRIES}")
        seen, folders = set(), set()
        for info, name in zip(infos, names):
            why = _unsafe(name, root + "/")
            if why:
                raise ZipRefused(f"unsafe path {name!r}: {why}")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ZipRefused(f"link {name!r}")
            # .NET opens only stored and deflated entries, and none that are encrypted.
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or info.flag_bits & 1:
                raise ZipRefused(f"{name!r} is encrypted or compressed in a way XONE Studio can't open (use deflate)")
            # Without the UTF-8 flag Python reads a name as cp437 and .NET as UTF-8: they'd see different names.
            if not name.isascii() and not info.flag_bits & 0x800:
                raise ZipRefused(f"{name!r} is not ASCII and the zip doesn't mark it as UTF-8")
            # Twice, or twice but for case (one file on Windows and macOS): the second can't be written.
            # Letter by letter, as the file system compares (casefold would make "ß" one with "ss").
            key = "".join(c.upper() if len(c.upper()) == 1 else c for c in name.rstrip("/"))
            parts = key.split("/")
            folders.update("/".join(parts[:i]) for i in range(1, len(parts)))
            if info.is_dir():
                folders.add(key)
                continue
            if key in seen:
                raise ZipRefused(f"{name!r} is in the zip twice (case aside)")
            seen.add(key)
            files += 1
            unpacked += info.file_size
        # A file where a folder of the same name has to be (a, a/b.wav): one of them can't be made.
        if clash := sorted(seen & folders):
            raise ZipRefused(f"{clash[0]!r} is both a file and a folder")
        if f"{root}/project.json" not in z.namelist():
            raise ZipRefused(f"{root}/project.json is missing")
    size = path.stat().st_size
    if unpacked == 0:
        raise ZipRefused(f"nothing to unpack: XONE Studio leaves out an entry whose unpackedSize is 0")
    if size > MAX_SIZE or unpacked > MAX_UNPACKED:
        raise ZipRefused(f"{size} bytes zipped, {unpacked} unpacked; XONE Studio takes at most {MAX_SIZE} and {MAX_UNPACKED}")
    return {"url": f"https://github.com/xonevn-ai/xone-studio-registry/releases/download/<tag>/{path.name}",
            "sha256": h.hexdigest(), "size": size, "root": root, "files": files, "unpackedSize": unpacked}


def cmd_inspect(args) -> int:
    """Prints the asset block of a zip XONE Studio would unpack; the reason when it would refuse it."""
    try:
        print(json.dumps(survey_zip(Path(args.file)), indent=2))
    except ZipRefused as e:
        print(f"error: {e}")
        return 1
    return 0


def _fetch(url: str, dest: Path, limit: int) -> None:
    """The asset at url into dest (XONE_PROJECT_ASSETS/<name> when set), refusing more than limit bytes."""
    local = os.environ.get("XONE_PROJECT_ASSETS")
    if local:
        shutil.copyfile(Path(local) / url.rsplit("/", 1)[-1], dest)
        return
    req = urllib.request.Request(url, headers={"User-Agent": "xone-studio-registry-verify"})
    with urllib.request.urlopen(req, timeout=60) as r, dest.open("wb") as f:
        got = 0
        while chunk := r.read(1 << 20):
            got += len(chunk)
            if got > limit:
                raise ZipRefused(f"more than {limit} bytes")
            f.write(chunk)


def cmd_verify(args) -> int:
    """Each project's newest version, downloaded and checked against its manifest, as XONE Studio would."""
    manifests = {m["id"]: m for _, m in load_manifests(Path(args.packs))}
    failures = 0
    for pid in args.ids or sorted(manifests):
        m = manifests.get(pid)
        if m is None:
            print(f"FAIL  {pid}: no such project")
            failures += 1
            continue
        latest = m["versions"][0]
        asset = latest["asset"]
        label = f"{pid} {latest['version']}"
        with tempfile.TemporaryDirectory(prefix="xone-verify-") as tmp:
            zp = Path(tmp) / "asset.zip"
            try:
                _fetch(asset["url"], zp, asset["size"])
                got = survey_zip(zp)
                diff = [f"{k} {got[k]} != manifest {asset[k]}" for k in ("size", "sha256", "root", "files", "unpackedSize")
                        if got[k] != asset[k]]
                if diff:
                    raise ZipRefused("; ".join(diff))
                print(f"ok    {label} ({got['files']} files, {got['size']} bytes)")
            except Exception as e:  # noqa: BLE001 — report and carry on
                print(f"FAIL  {label}: {e}")
                failures += 1
    print(f"{failures} failure(s)")
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("--packs", default=str(PACKS))
    v.set_defaults(func=cmd_validate)
    b = sub.add_parser("build")
    b.add_argument("--out", default=str(ROOT.parent / "dist" / "projects"))
    b.add_argument("--packs", default=str(PACKS))
    b.set_defaults(func=cmd_build)
    i = sub.add_parser("inspect")
    i.add_argument("file")
    i.set_defaults(func=cmd_inspect)
    vf = sub.add_parser("verify")
    vf.add_argument("ids", nargs="*")
    vf.add_argument("--packs", default=str(PACKS))
    vf.set_defaults(func=cmd_verify)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
