#!/usr/bin/env python3
"""Draw the pixel word mark and icon of signpost and baton as SVG.

The same file lives in both repositories. It reads the plugin name from
.claude-plugin/plugin.json and writes, next to this script:

    logo-light.svg   word mark for light backgrounds
    logo-dark.svg    word mark for dark backgrounds
    icon-light.svg   icon alone, for light backgrounds
    icon-dark.svg    icon alone, for dark backgrounds

Usage:  python3 assets/brand/make_brand.py [signpost|baton]

Everything sits on one grid of cells. One art pixel (of the icon and of the
letters) is two cells wide, so outlines and depth can be finer than the art.
Depth: a stepped vertical gradient, a one-cell dark outline, a light inner
rim on the upper left and a block extrusion three cells deep.

Letters: glyph bitmaps derived from "Press Start 2P" by CodeMan38, in
pixel_glyphs.py under the SIL Open Font License 1.1 (see OFL.txt); this
script itself is MIT. Pure Python 3.8+, no packages needed.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
UNIT = 2          # cells per art pixel
MARGIN = 3        # free cells around the art for outline and extrusion
DEPTH = 3         # extrusion in cells
STEPS = 6         # gradient steps
GAP = 4           # art pixels between icon and word

# ------------------------------------------------------------------ letters
# Font Software under the SIL OFL 1.1, kept in its own file (see pixel_glyphs.py).
from pixel_glyphs import GLYPHS  # noqa: E402

# ------------------------------------------------------------------ icons
# Materials: S body, H highlight, D shade, P post, E end cap, B grip band,
# L speed line (drawn without outline). 16 x 16 art pixels.
SIGNPOST = """
.......PP.......
..SSSSSSSSSS....
..SSSSSSSSSSS...
..SSSSSSSSSSSS..
..SSSSSSSSSSS...
..SSSSSSSSSS....
.......PP.......
.......PP.......
....SSSSSSSSSS..
...SSSSSSSSSSS..
..SSSSSSSSSSSS..
...SSSSSSSSSSS..
....SSSSSSSSSS..
.......PP.......
.......PP.......
.....PPPPPP.....
"""

BATON = """
................
................
............EE..
..L........HSEE.
.L........HSSSE.
L........BBSSD..
........HSBBD...
..L....HSSSB....
.L....HSSSD.....
L....BSSSD......
....HBBSD.......
...HSSBB........
..ESSSD.........
..EESD..........
...EE...........
................
"""

# top and bottom of the fill ramp; ink = outline; deep = extrusion; rim = inner light edge
PALETTES = {
    "signpost": {
        "light": dict(top="#3fd07f", bottom="#007a41", ink="#05301a", deep="#0b5a31", rim="#c8f7da"),
        "dark": dict(top="#86f0b0", bottom="#17a35c", ink="#02160c", deep="#0a4426", rim="#e6fff0"),
    },
    "baton": {
        "light": dict(top="#ffb04a", bottom="#e2520c", ink="#3b1303", deep="#8a3006", rim="#ffe6c2"),
        "dark": dict(top="#ffc56e", bottom="#f2661a", ink="#1c0901", deep="#6a2405", rim="#fff1dc"),
    },
}
ICONS = {"signpost": SIGNPOST, "baton": BATON}


# ------------------------------------------------------------------ colour
def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    a, b = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def material_colour(m, row, height, p):
    ramp = [mix(p["top"], p["bottom"], i / (STEPS - 1)) for i in range(STEPS)]
    i = min(STEPS - 1, row * STEPS // height)
    darker = lambda k: ramp[min(STEPS - 1, i + k)]
    if m == "H":
        return ramp[max(0, i - 2)]
    if m == "D":
        return darker(2)
    if m == "B":
        return mix(darker(2), p["ink"], 0.45)
    if m == "E":
        return mix(ramp[max(0, i - 1)], p["ink"], 0.35)
    if m == "P":
        return mix(darker(1), p["ink"], 0.55)
    if m == "L":
        return ramp[2]
    return ramp[i]


# ------------------------------------------------------------------ shapes
def icon_pixels(name):
    lines = ICONS[name].strip("\n").splitlines()
    return {(x, y): m for y, l in enumerate(lines) for x, m in enumerate(l) if m != "."}, 16


def word_pixels(word):
    px, x0 = {}, 0
    for ch in word:
        for y, line in enumerate(GLYPHS[ch]):
            for x, c in enumerate(line):
                if c == "#":
                    px[(x0 + x, y)] = "S"
        x0 += 8
    left = min(x for x, _ in px)
    return {(x - left, y): m for (x, y), m in px.items()}, 8


def to_cells(pixels, height, ox, oy, p):
    """Art pixels to coloured cells: {cell: (material, colour)}."""
    out = {}
    for (x, y), m in pixels.items():
        colour = material_colour(m, y, height, p)
        for dy in range(UNIT):
            for dx in range(UNIT):
                out[(ox + x * UNIT + dx, oy + y * UNIT + dy)] = (m, colour)
    return out


def shade(cells, p):
    """Add outline, rim and extrusion. Returns {cell: colour}."""
    body = {c for c, (m, _) in cells.items() if m != "L"}
    ring = {(x + dx, y + dy) for x, y in body for dx in (-1, 0, 1) for dy in (-1, 0, 1)} - body
    shape = body | ring
    out = {}
    for d in range(DEPTH, 0, -1):
        tone = p["deep"] if d > 1 else mix(p["deep"], p["ink"], 0.5)
        for x, y in shape:
            out[(x + d, y + d)] = tone
    for c in ring:
        out[c] = p["ink"]
    for (x, y) in body:
        m, colour = cells[(x, y)]
        edge = (x - 1, y) not in body or (x, y - 1) not in body
        out[(x, y)] = mix(colour, p["rim"], 0.55) if edge and m not in "BP" else colour
    for c, (m, colour) in cells.items():
        if m == "L":
            out.setdefault(c, colour)
    return out


# ------------------------------------------------------------------ output
def svg(out, width, height, scale, title):
    rows = {}
    for (x, y), c in out.items():
        rows.setdefault(y, {})[x] = c
    rects = []
    for y in sorted(rows):
        xs = sorted(rows[y])
        i = 0
        while i < len(xs):
            j = i
            while j + 1 < len(xs) and xs[j + 1] == xs[j] + 1 and rows[y][xs[j + 1]] == rows[y][xs[i]]:
                j += 1
            rects.append(f'<rect x="{xs[i]}" y="{y}" width="{xs[j] - xs[i] + 1}" height="1" fill="{rows[y][xs[i]]}"/>')
            i = j + 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width * scale}" height="{height * scale}" shape-rendering="crispEdges" '
            f'role="img" aria-label="{title}"><title>{title}</title>\n' + "\n".join(rects) + "\n</svg>\n")


def build(name):
    icon, ih = icon_pixels(name)
    word, wh = word_pixels(name)
    ww = max(x for x, _ in word) + 1
    side = MARGIN + 16 * UNIT + MARGIN + DEPTH
    for mode, p in PALETTES[name].items():
        # icon alone, square
        out = shade(to_cells(icon, ih, MARGIN, MARGIN, p), p)
        (HERE / f"icon-{mode}.svg").write_text(svg(out, side, side, 8, name))
        # word mark: icon left, word right, centred on the icon
        tx = MARGIN + (16 + GAP) * UNIT
        ty = MARGIN + (16 - wh) * UNIT // 2
        out = shade(to_cells(icon, ih, MARGIN, MARGIN, p), p)
        out.update(shade(to_cells(word, wh, tx, ty, p), p))
        width = tx + ww * UNIT + MARGIN + DEPTH
        (HERE / f"logo-{mode}.svg").write_text(svg(out, width, side, 3, name))


def main():
    if len(sys.argv) > 1:
        name = sys.argv[1]
    else:
        manifest = HERE.parent.parent / ".claude-plugin" / "plugin.json"
        name = json.loads(manifest.read_text())["name"]
    if name not in ICONS:
        sys.exit(f"unknown mark: {name} (expected one of {', '.join(ICONS)})")
    build(name)
    print(f"wrote {name}: logo-light.svg, logo-dark.svg, icon-light.svg, icon-dark.svg in {HERE}")


if __name__ == "__main__":
    main()
