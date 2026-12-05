"""Trim the white matte just outside a transparent cut-out's line.

    python3 -I trim_fringe.py <in.png> <out.png> [rounds] [threshold]

The picture arrives cut out but keeps a white fringe where the old background met the line; each
round drops the light pixels that touch transparency, so the line becomes the silhouette.
"""

import sys

from PIL import Image

ROUNDS = 6
THRESHOLD = 185


def main(src, dst, rounds=ROUNDS, threshold=THRESHOLD):
    im = Image.open(src).convert("RGBA")
    px = im.load()
    w, h = im.size
    dropped = 0
    for _ in range(rounds):
        edge = [(x, y) for y in range(h) for x in range(w)
                if px[x, y][3] >= 128 and min(px[x, y][:3]) > threshold
                and any(0 <= x + dx < w and 0 <= y + dy < h and px[x + dx, y + dy][3] < 128
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
        if not edge:
            break
        for x, y in edge:
            px[x, y] = (255, 255, 255, 0)
        dropped += len(edge)
    im.save(dst)
    print(f"{dst}: {dropped} fringe pixels trimmed, bbox {im.getchannel('A').getbbox()}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2],
         int(sys.argv[3]) if len(sys.argv) > 3 else ROUNDS,
         int(sys.argv[4]) if len(sys.argv) > 4 else THRESHOLD)
