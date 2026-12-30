#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 XONE and contributors.
"""Makes XONE's own themes (themes/xone-*.json) from a built-in theme of XONE Studio.

    python3 scripts/xone_themes.py --dark <studio-dark.json> --light <studio-light.json>

The base files are the app's built-in themes (src/managed/Nota.App/Theme/Themes/ in
Xone-Studio-Desktop). Each XONE theme recolours one of them while keeping every colour's
relative luminance, so every readability pairing the built-in theme meets (contrast of text on
surfaces, ink on fills) is met unchanged:

- the greys take the hue of XONE Studio's violet (#2E1766, the app icon) with a little saturation;
- the accent family (Accent*, SystemAccent*, BorderBrass) turns from Nota's orange to violet;
- red (Record), green (meters) and the track colours stay, as the brand brief asks: the accent
  must not be confused with them.

The JSON files this writes are what the registry publishes; this script is how they were made.
"""
import argparse
import colorsys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIOLET_HUE = 258 / 360          # #2E1766

ACCENT = ("Accent", "SystemAccent", "BorderBrass")

THEMES = [
    # id, name, base, grey saturation, accent hue, accent saturation boost
    ("xone-tim", "XONE Tím", "dark", 0.10, 262 / 360, 1.00),
    ("xone-tim-dem", "XONE Tím Đêm", "dark", 0.28, 270 / 360, 1.00),
    ("xone-sang", "XONE Sáng", "light", 0.12, 262 / 360, 0.85),
]


def lin(c):
    c /= 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb):
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def parse(hexs):
    h = hexs.lstrip("#")
    a = h[:2] if len(h) == 8 else None
    h = h[2:] if len(h) == 8 else h
    return a, (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def fmt(a, rgb):
    body = "".join(f"{max(0, min(255, round(v))):02X}" for v in rgb)
    return f"#{a.upper()}{body}" if a else f"#{body}"


def recolour(rgb, hue, sat):
    """rgb with the given hue and HLS saturation, its lightness searched so the relative luminance
    stays the same as rgb's."""
    target = luminance(rgb)
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        cand = tuple(v * 255 for v in colorsys.hls_to_rgb(hue, mid, sat))
        if luminance(cand) < target:
            lo = mid
        else:
            hi = mid
    best = None
    for l in (lo, hi):
        cand = tuple(round(v * 255) for v in colorsys.hls_to_rgb(hue, l, sat))
        d = abs(luminance(cand) - target)
        if best is None or d < best[0]:
            best = (d, cand)
    return best[1]


def make(base, tid, name, grey_sat, accent_hue, accent_boost):
    colors = {}
    for token, value in base["colors"].items():
        a, rgb = parse(value)
        if a is not None and a.upper() != "FF":
            colors[token] = value            # translucent white/black wells and shadows stay
            continue
        h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
        if token.startswith(ACCENT):
            colors[token] = fmt(a, recolour(rgb, accent_hue, min(1.0, s * accent_boost)))
        elif s < 0.12 or l < 0.06 or l > 0.97 and s < 0.3:
            # a grey: tint it (pure white and black stay)
            colors[token] = value if rgb in ((255, 255, 255), (0, 0, 0)) else fmt(a, recolour(rgb, VIOLET_HUE, grey_sat))
        else:
            colors[token] = value
    return {"formatVersion": 1, "id": tid, "name": name, "kind": base["kind"], "colors": colors}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dark", required=True)
    ap.add_argument("--light", required=True)
    args = ap.parse_args()
    bases = {k: json.loads(Path(p).read_text(encoding="utf-8")) for k, p in (("dark", args.dark), ("light", args.light))}
    for tid, name, kind, grey, hue, boost in THEMES:
        theme = make(bases[kind], tid, name, grey, hue, boost)
        out = ROOT / "themes" / f"{tid}.json"
        out.write_text(json.dumps(theme, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print("wrote", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
