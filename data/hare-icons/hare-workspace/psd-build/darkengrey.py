"""Deepen a cut-out's grey outline to near-black, leaving coloured and light areas alone.

    python3 -I darkengrey.py <cut-out.png> <out.png>

Grey, opaque pixels (little colour in them) darker than light grey become half as bright; the
half-transparent fringe along the outline becomes black.
"""

import sys

from PIL import Image

COLOURLESS = 22  # max channel minus min channel below this: a grey (the pale pink of shading is 40)
LIGHT = 205  # ... and darker than this: the line


def main():
    img = Image.open(sys.argv[1]).convert("RGBA")
    out = bytearray()
    changed = 0
    for r, g, b, a in img.getdata():
        light = 0.2126 * r + 0.7152 * g + 0.0722 * b
        if a and max(r, g, b) - min(r, g, b) < COLOURLESS and light < LIGHT:
            if a < 250:
                r = g = b = 0
            else:
                r = g = b = round(light * 0.5)
            changed += 1
        out += bytes((round(r), round(g), round(b), a))
    Image.frombytes("RGBA", img.size, bytes(out)).save(sys.argv[2])
    print(sys.argv[2], img.size, changed, "line pixels deepened")


if __name__ == "__main__":
    main()
