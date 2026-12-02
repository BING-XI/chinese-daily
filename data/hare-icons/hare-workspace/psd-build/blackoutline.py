"""Take the grey-teal fringe off a cut-out's dark outline: the half-transparent pixels along a dark line
become black, and the solid dark line itself becomes neutral.

    python3 -I blackoutline.py <cut-out.png> <out.png>
"""

import sys

from PIL import Image

FRINGE = 150  # a half-transparent pixel darker than this is the outline's anti-aliased edge
DARK = 110  # a solid pixel darker than this is the line itself


def main():
    img = Image.open(sys.argv[1]).convert("RGBA")
    out = bytearray()
    changed = 0
    for r, g, b, a in img.getdata():
        light = 0.2126 * r + 0.7152 * g + 0.0722 * b
        if a and a < 250 and light < FRINGE:
            r = g = b = 0
            changed += 1
        elif a and light < DARK:
            r = g = b = round(light * 0.75)
            changed += 1
        out += bytes((round(r), round(g), round(b), a))
    Image.frombytes("RGBA", img.size, bytes(out)).save(sys.argv[2])
    print(sys.argv[2], img.size, changed, "pixels made black or neutral")


if __name__ == "__main__":
    main()
