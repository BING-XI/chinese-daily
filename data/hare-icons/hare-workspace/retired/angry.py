"""Carry the angry sticker's body a little below its picture and close its outline there.

    python3 -I angry.py <cut-out from Photoshop> <out.png>

The cut-out is enlarged 4x (smoothly), a round-cornered block of body is added below its last row,
between the body's outer edges, and the block is outlined in the sticker's own line colour and weight.
"""

import sys

from PIL import Image, ImageDraw

SCALE = 4
LOWER = 16 * SCALE  # how far the body is carried below the picture
CORNER = 12 * SCALE
LINE_DARK = 100  # luminance below this: an outline pixel


def luminance(c):
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def trim_halo(img, rounds=2):
    """Drop the light pixels that sit right against the transparent edge: kept background beyond the line."""
    px = img.load()
    w, h = img.size
    dropped = 0
    for _ in range(rounds):
        edge = [(x, y) for y in range(h) for x in range(w)
                if px[x, y][3] >= 128 and min(px[x, y][:3]) > 185
                and any(0 <= x + dx < w and 0 <= y + dy < h and px[x + dx, y + dy][3] < 128
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
        for x, y in edge:
            px[x, y] = (255, 255, 255, 0)
        dropped += len(edge)
    print("halo pixels dropped:", dropped)
    return img


def main():
    small = trim_halo(Image.open(sys.argv[1]).convert("RGBA"))
    cut = small.resize((small.width * SCALE, small.height * SCALE), Image.LANCZOS)
    w, h = cut.size
    alpha = cut.getchannel("A")
    row = [x for x in range(w) if alpha.getpixel((x, h - 1)) > 128]
    left, right = row[0], row[-1]
    # the sticker's line: the median of its dark opaque pixels, and how thick it is on the head's side
    dark = sorted((p for p in small.getdata() if p[3] > 200 and luminance(p[:3]) < LINE_DARK), key=lambda p: luminance(p[:3]))
    mid = dark[len(dark) // 2][:3] if dark else (60, 48, 42)
    xs = [x for x in range(w) if alpha.getpixel((x, round(h * 0.5))) > 128]
    thick = max(3, sum(1 for x in xs[:12] if luminance(cut.getpixel((x, round(h * 0.5)))[:3]) < 140))
    # the outermost ring of the picture takes the line's colour: a continuous outline, no pale dots
    px = cut.load()
    ring = [(x, y) for y in range(h) for x in range(w)
            if px[x, y][3] >= 100 and any(0 <= x + dx < w and 0 <= y + dy < h and px[x + dx, y + dy][3] < 100
                                           for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
    for x, y in ring:
        px[x, y] = mid + (px[x, y][3],)
    print("outline ring recoloured:", len(ring), "pixels")
    out = Image.new("RGBA", (w, h + LOWER), (0, 0, 0, 0))
    out.paste(cut, (0, 0))
    block = Image.new("RGBA", out.size, (0, 0, 0, 0))
    ImageDraw.Draw(block).rounded_rectangle([left, h - 4 * SCALE, right, h + LOWER - 1], radius=CORNER,
                                            fill=(254, 253, 252, 255), outline=mid + (255,), width=thick)
    out.paste(block.crop((0, h, w, out.height)), (0, h))   # only the rows below the picture come from the block
    out.save(sys.argv[2])
    print(sys.argv[2], out.size, "body x", left, "-", right, "| line", mid, "thickness", thick)


if __name__ == "__main__":
    main()
