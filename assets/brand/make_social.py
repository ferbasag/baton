#!/usr/bin/env python3
"""Draw the PNG images of baton: the social preview and the plugin icon.

social-preview.png (1280 x 640, next to this script): GitHub shows it when a
link to the repository is shared. It reuses the word mark of make_brand.py
(dark palette) and sets the tagline below it in the same pixel letters, with
a quiet second line that says what it is.
.claude-plugin/icon.png (1024 x 1024): the icon alone on the same ground, for
the plugin directory, which takes no SVG.

Usage:  python3 assets/brand/make_social.py   (writes both)

Letters: glyph bitmaps from pixel_glyphs.py (SIL Open Font License 1.1, see
OFL.txt); this script itself is MIT. Pure Python 3.8+, no packages needed.
"""
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_brand as mb  # noqa: E402
from pixel_glyphs import GLYPHS  # noqa: E402

NAME = "baton"
WIDTH, HEIGHT = 1280, 640
BACKGROUND = "#140a04"      # near black, tinted towards the mark's orange
TAGLINE = "Hand over, start fresh."
LINE2 = "Claude Code plugin"
TAGLINE_COLOUR = "#fff1dc"  # the rim tone of the dark palette
LINE2_COLOUR = "#9a6a48"    # quiet, a muted orange
ICON_SIDE, ICON_SCALE = 1024, 18
MARK_SCALE = 6              # screen pixels per cell of the word mark
TEXT_SCALE = 4              # screen pixels per glyph pixel of the tagline
LINE2_SCALE = 3
GAP_MARK_TEXT = 72          # screen pixels between mark and tagline
GAP_TEXT_LINE2 = 28


def word_mark():
    """Cells of the dark word mark, exactly as make_brand.build draws it."""
    p = mb.PALETTES[NAME]["dark"]
    icon, ih = mb.icon_pixels(NAME)
    word, wh = mb.word_pixels(NAME)
    tx = mb.MARGIN + (16 + mb.GAP) * mb.UNIT
    ty = mb.MARGIN + (16 - wh) * mb.UNIT // 2
    out = mb.shade(mb.to_cells(icon, ih, mb.MARGIN, mb.MARGIN, p), p)
    out.update(mb.shade(mb.to_cells(word, wh, tx, ty, p), p))
    return out


def text_cells(text, colour):
    """Pixel letters of a line, 8 cells per character, trimmed to the ink."""
    out = {}
    for i, ch in enumerate(text):
        if ch == " ":
            continue
        for y, row in enumerate(GLYPHS[ch]):
            for x, c in enumerate(row):
                if c == "#":
                    out[(i * 8 + x, y)] = colour
    return out


def bounds(cells):
    xs = [x for x, _ in cells]
    ys = [y for _, y in cells]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def paint(canvas, cells, scale, top, shadow=0):
    """Paint cells at a scale, upper edge at top, centred horizontally on what the eye sees:
    `shadow` cells of extrusion on the right are left out of the width."""
    x0, y0, x1, _ = bounds(cells)
    left = (len(canvas[0]) // 3 - (x1 - x0 - shadow) * scale) // 2
    for (x, y), colour in cells.items():
        r, g, b = mb.rgb(colour)
        px, py = left + (x - x0) * scale, top + (y - y0) * scale
        for yy in range(py, py + scale):
            row = canvas[yy]
            row[px * 3:(px + scale) * 3] = bytes((r, g, b)) * scale


def blank(width, height):
    return [bytearray(bytes(mb.rgb(BACKGROUND)) * width) for _ in range(height)]


def png(canvas):
    width, height = len(canvas[0]) // 3, len(canvas)
    raw = b"".join(b"\x00" + bytes(row) for row in canvas)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def build(path=HERE / "social-preview.png"):
    blocks = [
        (word_mark(), MARK_SCALE, 0, mb.DEPTH),
        (text_cells(TAGLINE, TAGLINE_COLOUR), TEXT_SCALE, GAP_MARK_TEXT, 0),
        (text_cells(LINE2, LINE2_COLOUR), LINE2_SCALE, GAP_TEXT_LINE2, 0),
    ]
    heights = [(bounds(c)[3] - bounds(c)[1]) * s for c, s, _, _ in blocks]
    total = sum(heights) + sum(g for _, _, g, _ in blocks)
    top = (HEIGHT - total) // 2
    canvas = blank(WIDTH, HEIGHT)
    for (cells, scale, gap, shadow), h in zip(blocks, heights):
        top += gap
        paint(canvas, cells, scale, top, shadow)
        top += h
    path.write_bytes(png(canvas))
    return path


def build_icon(path=HERE.parent.parent / ".claude-plugin" / "icon.png"):
    p = mb.PALETTES[NAME]["dark"]
    icon, ih = mb.icon_pixels(NAME)
    cells = mb.shade(mb.to_cells(icon, ih, mb.MARGIN, mb.MARGIN, p), p)
    _, y0, _, y1 = bounds(cells)
    canvas = blank(ICON_SIDE, ICON_SIDE)
    paint(canvas, cells, ICON_SCALE, (ICON_SIDE - (y1 - y0) * ICON_SCALE) // 2)
    path.write_bytes(png(canvas))
    return path


def main():
    print(f"wrote {build()}")
    print(f"wrote {build_icon()}")


if __name__ == "__main__":
    main()
