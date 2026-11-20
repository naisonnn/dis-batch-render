"""Measure object margins in transparent renders (alpha bounding box).

Usage:
    python tools/measure_margins.py <folder-or-png> [...]

Needs Pillow + numpy. Reports left/right/top/bottom margin and object width/height in % of the
image – used to calibrate and verify the framing rules (bottom 9 %, height 50/80 %).
"""
import glob
import os
import sys

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None


def measure(path, threshold=8):
    im = Image.open(path)
    if "A" not in im.getbands():
        return None
    w, h = im.size
    a = np.asarray(im.getchannel("A"))
    ys, xs = np.where(a > threshold)
    if xs.size == 0:
        return None
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    return {
        "left": x0 / w * 100, "right": (w - 1 - x1) / w * 100,
        "top": y0 / h * 100, "bottom": (h - 1 - y1) / h * 100,
        "width": (x1 - x0) / w * 100, "height": (y1 - y0) / h * 100,
    }


def main():
    files = []
    for arg in sys.argv[1:]:
        if os.path.isdir(arg):
            files += sorted(glob.glob(os.path.join(arg, "**", "*Transparent*.png"), recursive=True))
        else:
            files.append(arg)
    print(f"{'file':60s} {'left':>6s} {'right':>6s} {'top':>6s} {'bottom':>6s} {'width':>6s} {'height':>6s}")
    for f in files:
        m = measure(f)
        if m:
            print(f"{os.path.basename(f)[:60]:60s} " + " ".join(f"{m[k]:6.1f}" for k in
                  ("left", "right", "top", "bottom", "width", "height")))


if __name__ == "__main__":
    main()
