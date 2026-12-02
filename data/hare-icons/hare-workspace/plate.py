"""Imitate the faceted flag of new2.jpg procedurally and set its real stars on top.

    python3 -I plate.py <new2.jpg> <out.png>

The facets are a jittered grid of quads that tiles the whole plate, each shaded gently from one side to
the other, in colours sampled from the parts of new2.jpg that no rabbit covers. The stars are cut out
of new2.jpg itself (their yellowness against the red) and placed inside the tile's rounded corner.
"""

import math
import random
import sys

from PIL import Image, ImageDraw, ImageFilter

SIDE = 580
CELLS = 8  # per side: about 72 px facets, as in the artwork
JITTER = 0.24  # of a cell
SHADE = (0.12, 0.26)  # how much brighter the light side of a facet is than its dark side
SPREAD = 34  # facet colours stay within this of the artwork's mean colour, per channel
FACETS = [(165, 0, 560, 56), (0, 160, 158, 327), (545, 95, 580, 327)]  # rabbit-free, star-free
STARS = (0, 0, 165, 160)
STARS_AT, STARS_SCALE = (46, 34), 0.85


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def palette(src):
    """Facet colours as they occur in the picture, leaving out the darkest and lightest."""
    found = [p for box in FACETS for p in src.crop(box).getdata() if p[0] > 120 and p[0] > p[1] + 60 and p[2] < 120]
    mean = [sum(c[i] for c in found) / len(found) for i in range(3)]
    return [c for c in found if all(abs(c[i] - mean[i]) <= SPREAD for i in range(3))]


def shade_poly(plate, poly, colour, ux, uy, strength, cell):
    """Fill a polygon with a linear shade across it (pure Python, on the polygon's box only)."""
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    x0, y0 = max(0, math.floor(min(xs)) - 1), max(0, math.floor(min(ys)) - 1)
    x1, y1 = min(SIDE, math.ceil(max(xs)) + 1), min(SIDE, math.ceil(max(ys)) + 1)
    if x1 <= x0 or y1 <= y0:
        return
    pixels = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            t = ((x - cx) * ux + (y - cy) * uy) / cell * strength  # about -strength/2 .. +strength/2
            pixels.append(tuple(min(255, max(0, round(k * (1 + t)))) for k in colour))
    shade = Image.new("RGB", (x1 - x0, y1 - y0))
    shade.putdata(pixels)
    mask = Image.new("L", shade.size, 0)
    ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in poly], fill=255)
    plate.paste(shade, (x0, y0), mask)


def main():
    src = Image.open(sys.argv[1]).convert("RGB")
    rng = random.Random(11)
    colours = palette(src)
    cell = SIDE / CELLS
    # the corners of the facets: a grid with every point moved a little, so that no two facets are alike
    points = [[(i * cell + rng.uniform(-JITTER, JITTER) * cell, j * cell + rng.uniform(-JITTER, JITTER) * cell)
               for j in range(CELLS + 1)] for i in range(CELLS + 1)]
    plate = Image.new("RGB", (SIDE, SIDE), rng.choice(colours))
    for i in range(CELLS):
        for j in range(CELLS):
            quad = [points[i][j], points[i + 1][j], points[i + 1][j + 1], points[i][j + 1]]
            theta = rng.uniform(0, math.tau)
            ux, uy = math.cos(theta), math.sin(theta)
            strength = rng.uniform(*SHADE)
            if rng.random() < 0.4:  # some facets are folded in two
                for tri in ((quad[0], quad[1], quad[2]), (quad[0], quad[2], quad[3])):
                    shade_poly(plate, tri, rng.choice(colours), ux, uy, strength, cell)
            else:
                shade_poly(plate, quad, rng.choice(colours), ux, uy, strength, cell)
    plate = plate.filter(ImageFilter.GaussianBlur(2.0))

    # the stars: how yellow each pixel is against the red
    block = src.crop(STARS)
    alpha = Image.new("L", block.size)
    alpha.putdata([round(255 * clamp((min(r, g) - b - 45) / 55)) for r, g, b in block.getdata()])
    stars = block.copy()
    stars.putalpha(alpha)
    stars = stars.resize((round(block.width * STARS_SCALE), round(block.height * STARS_SCALE)), Image.LANCZOS)
    # the plate, and the same plate as two layers (the facets alone, the stars alone) for editing in layers
    root = sys.argv[2][:-4]
    plate.save(root + "-facets.png")
    layer = Image.new("RGBA", (SIDE, SIDE), (0, 0, 0, 0))
    layer.paste(stars, STARS_AT, stars)
    layer.save(root + "-stars.png")
    plate.paste(stars, STARS_AT, stars)
    plate.save(sys.argv[2])
    print(sys.argv[2], plate.size, "from", len(colours), "facet colours;", root + "-facets.png", root + "-stars.png")


if __name__ == "__main__":
    main()
