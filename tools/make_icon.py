#!/usr/bin/env python3
"""Draw the catalog icon: four tiles cut from four collections' overviews.

    .venv/bin/python tools/make_icon.py

Run after tools/overviews.py. Takes the centre square of the overview of a
SkySat 3D site (true ortho), the Brandenburg exercise (PlanetScope
reflectance), the Fort McKay land surface temperature and the Fort McKay
canopy height, and writes them as a 2 by 2 grid to
catalog/_assets/icon.png (256 by 256). No logo: the icon shows the data.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OVERVIEWS = ROOT / "build" / "overviews"
OUT = ROOT / "catalog" / "_assets" / "icon.png"
TILES = ["skysat-sp-crater", "brandenburg-agriculture", "ft-mckay-lst", "ft-mckay-fc-monitoring"]
CELL = 127
GAP = 2


def centre_square(cid: str) -> Image.Image:
    with rasterio.open(OVERVIEWS / f"{cid}.tif") as src:
        rgba = src.read()
    img = np.moveaxis(rgba, 0, -1)
    alpha = img[..., 3] > 0
    rows, cols = np.where(alpha)
    r0, r1, c0, c1 = rows.min(), rows.max(), cols.min(), cols.max()
    side = min(r1 - r0, c1 - c0) // 2
    rc, cc = (r0 + r1) // 2, (c0 + c1) // 2
    crop = img[rc - side // 2: rc + side // 2, cc - side // 2: cc + side // 2, :3]
    return Image.fromarray(crop).resize((CELL, CELL), Image.LANCZOS)


def main() -> int:
    icon = Image.new("RGB", (2 * CELL + GAP, 2 * CELL + GAP), "white")
    for i, cid in enumerate(TILES):
        icon.paste(centre_square(cid), ((i % 2) * (CELL + GAP), (i // 2) * (CELL + GAP)))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    icon.save(OUT, optimize=True)
    print(OUT, OUT.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
