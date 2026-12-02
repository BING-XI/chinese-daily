"""Give a cut-out's silhouette a continuous line, for an edge the cut left without one.

    python3 -I silhouette.py <cut-out.png> <out.png> [width]

The line is the ring just outside the cut-out's alpha, so it thickens the outline only: the
drawing's interior line art is untouched (unlike the Minimum filter, which grows every dark line).
Width is in pixels of the cut-out; 2 is the usual.
"""

import sys

from PIL import Image, ImageChops, ImageFilter

COLOUR = (32, 14, 14)  # the line art's near-black brown


def main(src, dst, width=2):
    im = Image.open(src).convert("RGBA")
    alpha = im.getchannel("A")
    ring = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(2 * width + 1)), alpha)
    outline = Image.new("RGBA", im.size, COLOUR + (0,))
    outline.putalpha(ring)
    canvas = Image.new("RGBA", im.size, (0, 0, 0, 0))
    canvas.alpha_composite(outline)
    canvas.alpha_composite(im)
    canvas.save(dst)
    print(f"{dst}: {width} px silhouette outline")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 2)
