"""The guide layer for the icon PSDs: the rounded tile the app clips to, and where its "lesson waiting" dot lands.

    python3 -I guide.py <out.png>     (512 x 512, transparent; thin dashed outlines)

Drawn with the same numbers as chinese_daily/icons.py: the tile has a 4 % margin and 20 % corner radius,
and the dot has a 21 % radius with its centre near the top right corner.
"""

import math
import sys

from PIL import Image, ImageDraw

SIDE = 512


def dashed_ellipse(d, cx, cy, r, colour, dash=9):
    circumference = 2 * math.pi * r
    count = int(circumference / dash)
    for i in range(count):
        if i % 2:
            continue
        a0, a1 = 2 * math.pi * i / count, 2 * math.pi * (i + 1) / count
        d.line([(cx + r * math.cos(a0), cy + r * math.sin(a0)), (cx + r * math.cos(a1), cy + r * math.sin(a1))],
               fill=colour, width=2)


def main():
    m, r = SIDE * 0.04, SIDE * 0.2
    img = Image.new("RGBA", (SIDE, SIDE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    white, black = (255, 255, 255, 230), (20, 20, 20, 230)
    for colour, pad in ((black, 1), (white, 0)):  # a dark line under a light one: visible on any colour
        d.rounded_rectangle([m - pad, m - pad, SIDE - m + pad, SIDE - m + pad], radius=r + pad, outline=colour, width=2)
    cx, cy, dot = SIDE - SIDE * 0.21 - m * 0.2, m * 0.2 + SIDE * 0.21, SIDE * 0.21
    dashed_ellipse(d, cx, cy, dot + 1, black)
    dashed_ellipse(d, cx, cy, dot, white)
    img.save(sys.argv[1])
    print(sys.argv[1], img.size)


if __name__ == "__main__":
    main()
