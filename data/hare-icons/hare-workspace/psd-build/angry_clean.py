"""Clean the angry picture's own transparency: its cream sticker border and warm shading become the
Hare's white, then the white fringe just outside the line is trimmed away.

    python3 -I angry_clean.py <hare-angry.gif> <out.png>

Unlike the Minimum filter this touches no dark line; the picture is already cut out, so no Select
Subject and no added body are needed. The body runs off the bottom of the picture and the icon's
crop lets the tile cut it.
"""

import sys

from PIL import Image, ImageOps

CREAM = 55        # a warm, low-saturation pixel: no more colour spread than this
PINK = 25         # ... and not pink (the ear's lining): red may lead green by less than this
LIGHT = 140       # ... and light enough to be paper or shading rather than line
WHITE = (250, 248, 246)
FRINGE = 185      # the white fringe to trim, from the edge inwards
ROUNDS = 6


def main(src, dst, flip=True):
    im = Image.open(src).convert("RGBA")
    px = im.load()
    w, h = im.size
    warmed = 0
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128:
                continue
            if (0.2126 * r + 0.7152 * g + 0.0722 * b) > LIGHT and max(r, g, b) - min(r, g, b) < CREAM and r - g < PINK:
                px[x, y] = WHITE + (a,)
                warmed += 1
    trimmed = 0
    for _ in range(ROUNDS):
        edge = [(x, y) for y in range(h) for x in range(w)
                if px[x, y][3] >= 128 and min(px[x, y][:3]) > FRINGE
                and any(0 <= x + dx < w and 0 <= y + dy < h and px[x + dx, y + dy][3] < 128
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
        for x, y in edge:
            px[x, y] = (255, 255, 255, 0)
        trimmed += len(edge)
    if flip:
        im = ImageOps.mirror(im)  # the source's cropped ear moves to the right, where the tile cuts it
    im.save(dst)
    print(f"{dst}: {warmed} cream pixels whitened, {trimmed} fringe pixels trimmed" + (", mirrored" if flip else ""))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--no-flip"]
    main(args[0], args[1], "--no-flip" not in sys.argv)
