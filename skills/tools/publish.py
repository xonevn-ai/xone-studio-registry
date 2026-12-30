#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0
"""Builds the registry index XONE Studio reads, and the archive of every skill version.

    python3 tools/publish.py build --out dist [--base-url URL | --release skills]

XONE: based on nota-daw/nota-skill-registry tools/publish.py (CC0-1.0). The XONE registry serves
the archives from GitHub Pages next to the index: `--base-url` is the public folder they are
served from (dist/archives), e.g.
https://xonevn-ai.github.io/xone-studio-registry/skills/archives

- Each skill becomes `<id>-<version>.zip`: its files at the archive root plus a NOTICE.txt
  (author, source, changes, licence; XONE), stored (no
  compression) with fixed timestamps and in sorted order, so the same files always give the
  same bytes and the same sha256.
- `dist/index.json` lists every skill with its kind, version, title, summary, tags, targets,
  requires, licence, author, and the archive's URL, size and sha256
  (nota-daw/nota, specs/143-mcp-skill-registry, contracts/skill-format.md).
- With `--release <tag>`, archives are uploaded to that GitHub release (created if missing)
  with the gh CLI. An archive already there is never replaced: if its bytes differ from the
  rebuilt one, the skill changed without a new version and the build fails.

Run it on `main` only (the publish workflow does); Nota fetches nothing else.
"""
import datetime
import hashlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check  # noqa: E402  (the same front-matter reader and rules)

REPO = os.environ.get("GITHUB_REPOSITORY", "xonevn-ai/xone-studio-registry")
STAMP = (1980, 1, 1, 0, 0, 0)


def number(v):
    return int(v) if isinstance(v, str) and v.isdigit() else v


def clean(v):
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [clean(x) for x in v]
    return number(v)


LICENSE_URLS = {"CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
                "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/"}
NOTICE_NAME = "NOTICE.txt"


def upstream():
    """skills/upstream.json: the skills taken from Nota's registry (XONE)."""
    path = os.path.join(check.ROOT, "upstream.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def front_matter(folder):
    with open(os.path.join(folder, "SKILL.md"), encoding="utf-8") as f:
        header, body = check.split_front_matter(f.read())
    return check.read_front_matter(header), body


def notice(top, sid, fm, up):
    """The NOTICE.txt shipped in each archive (CC-BY-4.0 section 3(a)): who wrote the skill, where it
    comes from, whether it was changed, and its licence."""
    lic = fm["license"]
    lines = [f"{sid} {fm['version']}", f"Author: {fm['author']}", f"Licence: {lic} {LICENSE_URLS.get(lic, '')}".rstrip()]
    if up and f"{top}/{sid}" in up["skills"]:
        lines += [f"Source: {up['repository']}/tree/{up['commit']}/{top}/{sid}",
                  f"Copyright (c) {up['copyright']}.",
                  up["modified"]]
    lines.append(f"Published by the XONE Studio registry: https://github.com/{REPO}")
    return "\n".join(lines) + "\n"


def archive(folder, extra=None):
    buf = io.BytesIO()
    files = {name: os.path.join(folder, name) for name in os.listdir(folder)}
    if extra:
        for name in extra:
            if name in files:
                raise SystemExit(f"{folder}: {name} is written by publish.py; remove it from the skill folder")
    entries = {**{n: None for n in files}, **(extra or {})}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, STAMP)
            info.external_attr = 0o644 << 16
            if name in files:
                with open(files[name], "rb") as f:
                    z.writestr(info, f.read())
            else:
                z.writestr(info, entries[name].encode("utf-8"))
    return buf.getvalue()


def skills():
    for top in check.KINDS:
        base = os.path.join(check.ROOT, top)
        if not os.path.isdir(base):
            continue
        for sid in sorted(os.listdir(base)):
            folder = os.path.join(base, sid)
            if os.path.isdir(folder) and not sid.startswith("."):
                yield top, sid, folder


def entry(sid, folder, data, base_url, note):
    fm, body = front_matter(folder)
    title = next((l[2:].strip() for l in body.split("\n") if l.startswith("# ")), sid)
    requires = fm.get("requires") or {}
    return {
        "id": sid,
        "kind": fm["kind"],
        "version": fm["version"],
        "title": title,
        "summary": fm["description"],
        "tags": fm.get("tags") or [],
        "targets": clean(fm.get("targets") or {}),
        "requires": {"plugins": requires.get("plugins") or [], "packs": requires.get("packs") or []},
        "license": fm["license"],
        "author": fm["author"],
        "notice": note,
        "url": f"{base_url}/{sid}-{fm['version']}.zip",
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def gh(*args, check_=True):
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=check_)


def release_assets(tag):
    if gh("release", "view", tag, "--repo", REPO, check_=False).returncode != 0:
        gh("release", "create", tag, "--repo", REPO, "--title", "Skill archives",
           "--notes", "One zip per skill version. Built by the publish workflow from main; index.json on Pages lists them.")
        return set()
    out = gh("release", "view", tag, "--repo", REPO, "--json", "assets")
    return {a["name"] for a in json.loads(out.stdout)["assets"]}


def build(out, tag, base=None):
    if check.main([]) != 0:
        print("publish: the registry does not pass tools/check.py")
        return 1
    os.makedirs(out, exist_ok=True)
    base_url = (f"https://github.com/{REPO}/releases/download/{tag}" if tag
                else base.rstrip("/") if base
                else pathlib.Path(os.path.abspath(os.path.join(out, "archives"))).as_uri())
    existing = release_assets(tag) if tag else set()
    entries, failures = [], 0
    up = upstream()
    with tempfile.TemporaryDirectory() as tmp:
        for top, sid, folder in skills():
            fm, _ = front_matter(folder)
            text = notice(top, sid, fm, up)
            data = archive(folder, {NOTICE_NAME: text})
            # The index carries the same credit in one line (extra keys are ignored by the app).
            e = entry(sid, folder, data, base_url, " ".join(text.strip().split("\n")[1:]))
            name = f"{sid}-{e['version']}.zip"
            path = os.path.join(tmp, name)
            with open(path, "wb") as f:
                f.write(data)
            if not tag:
                os.makedirs(os.path.join(out, "archives"), exist_ok=True)
                with open(os.path.join(out, "archives", name), "wb") as f:
                    f.write(data)
            elif name in existing:
                got = os.path.join(tmp, "published-" + name)
                gh("release", "download", tag, "--repo", REPO, "--pattern", name, "--output", got)
                with open(got, "rb") as f:
                    if f.read() != data:
                        print(f"{top}/{sid}: {name} is already published with other content; raise the version")
                        failures += 1
            else:
                gh("release", "upload", tag, path, "--repo", REPO)
                print(f"uploaded {name}")
            entries.append(e)
    if failures:
        return 1
    index = {"schema": 1,
             "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "skills": entries}
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"index.json: {len(entries)} skills")
    return 0


def main(argv):
    if not argv or argv[0] != "build" or "--out" not in argv:
        print(__doc__)
        return 2
    out = argv[argv.index("--out") + 1]
    tag = argv[argv.index("--release") + 1] if "--release" in argv else None
    base = argv[argv.index("--base-url") + 1] if "--base-url" in argv else None
    if tag and base:
        print("publish: --release and --base-url exclude each other")
        return 2
    return build(out, tag, base)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
