"""Turn the cream and peach fur of the brick Hare into white and light grey, inside the fur selection only.

    python3 -I recolour_fur.py <cut-out.png> <fur-mask.png> <out.png>

The fur's lightness is kept and mapped onto a white Hare's range: the cream (251,249,228) becomes pure
white, the deepest peach (243,202,172) becomes the light grey-lavender the white Hares shade with, and
the shades between follow. Pixels outside the mask are copied unchanged.
"""

import sys

from PIL import Image

CREAM = (251, 249, 228)
PEACH = (243, 202, 172)
SHADE = (226, 222, 228)


def luminance(r, g, b):
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def main():
    img = Image.open(sys.argv[1]).convert("RGBA")
    mask = Image.open(sys.argv[2]).convert("L")
    box = mask.getbbox()  # only the fur's neighbourhood is visited
    region, m = img.crop(box), mask.crop(box)
    top, low = luminance(*CREAM), luminance(*PEACH)
    span = top - low
    out = bytearray()
    for (r, g, b, a), cover in zip(region.getdata(), m.getdata()):
        if cover == 0 or a == 0:
            out += bytes((r, g, b, a))
            continue
        light = luminance(r, g, b)
        k = cover / 255  # the mask's soft edge
        if light >= low:  # from the deepest peach (grey) to the cream (white)
            t = min(1.0, (light - low) / span)
            fresh = [s + (255 - s) * t for s in SHADE]
        else:  # darker edge pixels keep their darkness, as a darker grey
            fresh = [c * light / low for c in SHADE]
        out += bytes(round(c + (f - c) * k) for c, f in zip((r, g, b), fresh))
        out.append(a)
    img.paste(Image.frombytes("RGBA", region.size, bytes(out)), box)
    img.save(sys.argv[3])
    print(sys.argv[3], img.size)


if __name__ == "__main__":
    main()
