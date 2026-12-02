"""Mark the fur of the brick Hare: its cream and peach tones, and nothing else.

    python3 -I furmask.py <brick cut-out.png> <mask.png>

White in the mask = fur (light, warm: red >= green >= blue, and far from white). Black = everything
else, i.e. the black outline, the green cap, the red star and the brown brick.
"""

import sys

from PIL import Image, ImageFilter


def main():
    img = Image.open(sys.argv[1]).convert("RGBA")
    out = bytearray()
    for r, g, b, a in img.getdata():
        fur = a > 128 and min(r, g, b) > 165 and r >= g >= b and 14 <= r - b <= 95
        out.append(255 if fur else 0)
    mask = Image.frombytes("L", img.size, bytes(out)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.6))
    mask.save(sys.argv[2])
    print(sys.argv[2], mask.size, "fur:", round(sum(out) / 255 / (img.width * img.height) * 100, 1), "% of the picture")


if __name__ == "__main__":
    main()
