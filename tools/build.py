#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 XONE and contributors.
"""Builds the whole site XONE Studio reads, one folder per registry:

    dist/themes/index.json     (+ index.html)
    dist/skills/index.json     (+ archives/<id>-<version>.zip)
    dist/samples/index.json    (+ index.html)
    dist/plugins/index.json    (+ index.html)
    dist/projects/index.json   (+ index.html; the zips are release assets of this repository)
    dist/index.html

    python3 tools/build.py [--out dist] [--base-url https://xonevn-ai.github.io/xone-studio-registry]

Each folder's own tool does the work and validates first; this fails if any of them fails, or if
a text still calls the app "Nota" (tools/xone_text.py check).
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_URL = "https://xonevn-ai.github.io/xone-studio-registry"


def run(*args):
    print("+", " ".join(args), flush=True)
    return subprocess.run([sys.executable, "-I", *args], cwd=ROOT).returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--base-url", default=BASE_URL)
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    base = args.base_url.rstrip("/")
    steps = [
        ("tools/xone_text.py", "check"),
        ("themes/scripts/registry.py", "build", "--out", os.path.join(out, "themes")),
        ("skills/tools/check.py",),
        ("skills/tools/publish.py", "build", "--out", os.path.join(out, "skills"), "--base-url", f"{base}/skills/archives"),
        ("samples/scripts/registry.py", "build", "--out", os.path.join(out, "samples")),
        ("plugins/scripts/registry.py", "build", "--out", os.path.join(out, "plugins")),
        ("projects/scripts/registry.py", "build", "--out", os.path.join(out, "projects")),
    ]
    for step in steps:
        if run(*step) != 0:
            print(f"build: {step[0]} failed")
            return 1

    counts = {}
    for kind, key in (("themes", "themes"), ("skills", "skills"), ("samples", "packs"), ("plugins", "plugins"), ("projects", "projects")):
        with open(os.path.join(out, kind, "index.json"), encoding="utf-8") as f:
            counts[kind] = len(json.load(f)[key])
    rows = "".join(f"<li><a href='{k}/index.json'>{k}/index.json</a> — {n}</li>" for k, n in counts.items())
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                "<title>XONE Studio registry</title>"
                "<style>body{font:15px system-ui;margin:2em;max-width:44em}</style>"
                "<h1>XONE Studio registry</h1>"
                "<p>Themes, skills, sample packs and plug-ins that XONE Studio installs from "
                "Settings ▸ Downloads, and the sample projects of File ▸ Sample projects. "
                "XONE Studio reads only these files.</p>"
                f"<ul>{rows}</ul>"
                "<p>Based on the Nota registries by the Nota DAW Team and contributors "
                "(nota-daw/nota-themes-registry, nota-skill-registry, nota-samples-registry, "
                "nota-plugins-registry). Every plug-in and sample pack keeps its own licence and "
                "authors. Source: <a href='https://github.com/xonevn-ai/xone-studio-registry'>"
                "xonevn-ai/xone-studio-registry</a>.</p>"
                "<p>The skills come from <a href='https://github.com/nota-daw/nota-skill-registry/tree/"
                "be2268e88b9aad161d9db9cb275d70758df77ae8'>nota-daw/nota-skill-registry</a> (commit be2268e8), "
                "© Nota DAW Team and contributors, licensed "
                "<a href='https://creativecommons.org/licenses/by/4.0/'>CC BY 4.0</a>. "
                "<b>Modified by XONE:</b> renamed for XONE Studio (texts call the app XONE Studio and "
                "built-in devices by their own word), a few descriptions shortened, versions raised. "
                "Each skill archive carries a NOTICE.txt with its author, source, changes and licence.</p>\n")
    open(os.path.join(out, ".nojekyll"), "w").close()
    print("built:", ", ".join(f"{k} {n}" for k, n in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
