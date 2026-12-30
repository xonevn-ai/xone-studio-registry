#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 XONE and contributors.
"""Puts XONE Studio's name into text written for Nota, the way the app itself does.

A port of ProductText.Of in XONE Studio (src/managed/Nota.Application/Branding/ProductText.cs):

- "Nota" meaning the app becomes "XONE Studio";
- a built-in device goes by its own word: "Nota Volt" reads "Volt" (XONE Studio shows devices
  that way, Nota.Engine.DeviceTitles);
- what stays "Nota": "Nota DAW Team", "Nota contributors" (credit), upstream's registries
  ("Nota plugin registry"), versions of Nota ("Nota 0.64"), and lower-case ids (`nota-volt`).

    python3 tools/xone_text.py apply      rewrite the skills, plug-in and sample descriptions in place
    python3 tools/xone_text.py check      exit 1 if any text still needs rewriting (CI)

Skill front matter keeps `author:` as it is: it is the credit for who wrote the skill.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME, UPSTREAM = "XONE Studio", "Nota"

DEVICES = ("Arp|Audio Effect Rack|Aurora|Auto Filter|Auto Shift|Bass|Beat Repeat|Ceiling|Chamber|Chord|Chorus|Color|"
           "Compressor|Consort|Crush|Delay|Drum Rack|Dynamic EQ-8|EQ-3|EQ-8|Flanger|Flux|Forge|Fusion|Grain|"
           "Instrument Rack|Keys|Kits|Length|Lens|Level|MIDI Effect Rack|Monolith|Mosaic|Operator|Orbit|Pendulum|"
           "Pentad|Phaser|Physical|Prism|Racks|Random|Reverb|Rhythm|Sampler|Scale|Shifter|Shutter|Strata|Synth|"
           "Transient|Twin|Utility|Valve|Velocity|Vintage|Vocoder|Volt")
KEEP = r"DAW\s+Team|contributors\b|\d|(?:plugin|plug-in|sample|skill|theme)s?\s+registry"
# Not after a letter, digit, "/", "_" or "-"; not before a letter/digit/"_"/"-", a dotted code name,
# or one of KEEP / a device name.
APP_NAME = re.compile(r"(?<![\w/-])Nota(?![\w-])(?!\.[A-Z])(?!\s+(?:" + KEEP + r"|(?:" + DEVICES + r")\b))")
FAMILY = re.compile(r"(?<![\w/-])Nota\s+(?=(?:" + DEVICES + r")\b)")


def of(text: str) -> str:
    if UPSTREAM not in text:
        return text
    return FAMILY.sub("", APP_NAME.sub(NAME, text))


def skill_files():
    base = os.path.join(ROOT, "skills")
    for top in ("devices", "genres", "plugins", "workflow"):
        d = os.path.join(base, top)
        if not os.path.isdir(d):
            continue
        for sid in sorted(os.listdir(d)):
            p = os.path.join(d, sid, "SKILL.md")
            if os.path.isfile(p):
                yield p


def rewrite_skill(text: str) -> str:
    lines = text.split("\n")
    out, in_fm, fm_done = [], False, False
    for i, line in enumerate(lines):
        if i == 0 and line.rstrip() == "---":
            in_fm = True
            out.append(line)
            continue
        if in_fm and not fm_done and line.rstrip() == "---":
            fm_done = True
            out.append(line)
            continue
        if in_fm and not fm_done and line.startswith("author:"):
            out.append(line)          # credit stays as written
            continue
        out.append(of(line))
    return "\n".join(out)


def manifest_files():
    for folder, sub in (("plugins", "plugins"), ("samples", "packs")):
        d = os.path.join(ROOT, folder, sub)
        for name in sorted(os.listdir(d)):
            if name.endswith(".json"):
                yield os.path.join(d, name)


def rewrite_manifest(text: str) -> str:
    m = json.loads(text)
    for key in ("description", "notes"):
        if isinstance(m.get(key), str):
            m[key] = of(m[key])
    return json.dumps(m, indent=2, ensure_ascii=False) + "\n"


def main(argv):
    if not argv or argv[0] not in ("apply", "check"):
        print(__doc__)
        return 2
    changed = []
    for path in list(skill_files()) + list(manifest_files()):
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
        new = rewrite_skill(text) if path.endswith(".md") else rewrite_manifest(text)
        if path.endswith(".json") and json.loads(new) == json.loads(text):
            continue
        if new != text:
            changed.append(os.path.relpath(path, ROOT))
            if argv[0] == "apply":
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(new)
    for c in changed:
        print(("rewrote " if argv[0] == "apply" else "needs XONE Studio's name: ") + c)
    print(f"{len(changed)} file(s)")
    return 1 if argv[0] == "check" and changed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
