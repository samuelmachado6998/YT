"""Paints assets/earth.png from Natural Earth coastlines (public domain). Usage: make_earth.py land.geojson ice.geojson out.png"""
import json
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

W, H = 2048, 1024


def mask(path):
    im = Image.new("L", (W * 2, H * 2), 0)
    d = ImageDraw.Draw(im)
    for f in json.load(open(path))["features"]:
        g = f["geometry"]
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            for k, ring in enumerate(poly):
                d.polygon([((x + 180) / 360 * W * 2, (90 - y) / 180 * H * 2) for x, y in ring], fill=255 if k == 0 else 0)
    return np.asarray(im.resize((W, H), Image.LANCZOS)) / 255


land, ice = mask(sys.argv[1]), mask(sys.argv[2])
r = np.random.default_rng(1)
n = sum(gaussian_filter(r.normal(0, 1, (H, W)), s, mode="wrap") * s for s in (3, 8, 24, 60))
n = (n - n.min()) / (n.max() - n.min())
lat = np.abs(np.linspace(90, -90, H))[:, None] + (n - .5) * 26
c = lambda h: np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])
stops = [(0, "2f7a35"), (12, "4b8f3c"), (20, "c9a862"), (31, "d2b46e"), (38, "7d9a4a"), (52, "3f7a3c"), (64, "6b7f5a"), (72, "dfe6ea"), (90, "ffffff")]
g = np.stack([np.interp(lat, [s[0] for s in stops], [c(s[1])[i] for s in stops]) for i in range(3)], -1) * (.82 + .36 * n[..., None])
shelf = np.clip(gaussian_filter(land, 9) * 1.8, 0, 1)[..., None]
sea = c("0c3f86") * (1 - shelf) + c("2a8fc0") * shelf
img = sea * (1 - land[..., None]) + g * land[..., None]
img = img * (1 - ice[..., None]) + ice[..., None] * .97
Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(sys.argv[3])
