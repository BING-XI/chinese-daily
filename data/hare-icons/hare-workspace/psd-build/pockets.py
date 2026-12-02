"""Open enclosed pockets of background that a subject selection filled in: a flood from a seed through
near-white, opaque pixels, kept inside a box so that it cannot run into the picture.

    python3 -I pockets.py <cut-out.png> <out.png> x,y,x0,y0,x1,y1 [more ...]
"""

import sys

from PIL import Image

WHITE = 222  # a pixel whose darkest channel is above this counts as white


def open_pocket(px, seed, box):
    x0, y0, x1, y1 = box
    sx, sy = seed
    if px[sx, sy][3] < 128 or min(px[sx, sy][:3]) < WHITE:
        raise SystemExit(f"seed {seed} is not white and opaque: {px[sx, sy]}")
    stack, cleared = [seed], 0
    px[sx, sy] = (255, 255, 255, 0)
    while stack:
        x, y = stack.pop()
        cleared += 1
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if x0 <= nx <= x1 and y0 <= ny <= y1:
                r, g, b, a = px[nx, ny]
                if a >= 128 and min(r, g, b) >= WHITE:
                    px[nx, ny] = (255, 255, 255, 0)
                    stack.append((nx, ny))
    return cleared


def main():
    img = Image.open(sys.argv[1]).convert("RGBA")
    px = img.load()
    for spec in sys.argv[3:]:
        parts = [int(v) for v in spec.split(",")]
        seed, box = tuple(parts[:2]), tuple(parts[2:6])
        print(f"pocket at {seed}: {open_pocket(px, seed, box)} pixels cleared")
    img.save(sys.argv[2])
    print(sys.argv[2], img.size)


if __name__ == "__main__":
    main()
