#!/usr/bin/env python3
"""Build each collection's overview: an 8-bit RGBA COG and raster tiles.

    python3 tools/overviews.py            # collections whose items changed
    python3 tools/overviews.py --force    # all of them

Run after tools/build.py. For each collection with an `overview` asset key
in tools/site_config.py, the items are grouped by footprint and the newest
item at each place is drawn, so a time series over one area gives one
image (its latest date) and a set of sites gives every site. Each file is
read at a reduced size, using its internal overviews where it has them
(range requests, never the whole file when it has overviews), and drawn:

- an 8-bit RGB file as it is;
- a reflectance file through the bands and the linear stretch named in
  site_config (`bands`, `stretch`);
- a single-band product through a colour ramp over the 2nd to 98th
  percentile of its valid pixels, which the collection README states.

The images are reprojected to Web Mercator (EPSG:3857) and composited,
oldest first, into build/overviews/<collection>.tif: RGBA, DEFLATE,
512-pixel tiles, with internal overviews. The same pixels become
<collection>.pmtiles, PNG raster tiles that the styles draw (MBTiles via
gdal_translate, then the pmtiles package). A sidecar JSON records what it
was built from, so an unchanged collection keeps its overview. Needs
rasterio, numpy, pmtiles and gdal_translate on PATH.

A collection whose drawn files did not change reuses its published
overview (`_sources/overviews/<collection>.json` holds the digest and the
SHA-256 of both files), so the
weekly sync draws only what changed. `--force` redraws everything.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import site_config as cfg  # noqa: E402

OUT = ROOT / "build" / "catalog"
OVERVIEWS = ROOT / "build" / "overviews"
CHANGES = ROOT / "build" / "sync-collections.json"
MAX_SIDE = 4096          # pixels on the long side of a compact collection
SPARSE_M = 600.0         # metres per pixel for collections spread over continents
MAX_ZOOM_TILES = 16

# Colour ramps, as (position, (r, g, b)) anchors, sampled from matplotlib's
# viridis, inferno, Blues and YlGn.
RAMPS = {
    "viridis": [(0, (68, 1, 84)), (.25, (59, 82, 139)), (.5, (33, 145, 140)),
                (.75, (94, 201, 98)), (1, (253, 231, 37))],
    "inferno": [(0, (0, 0, 4)), (.25, (87, 16, 110)), (.5, (188, 55, 84)),
                (.75, (249, 142, 9)), (1, (252, 255, 164))],
    "Blues": [(0, (247, 251, 255)), (.25, (198, 219, 239)), (.5, (107, 174, 214)),
              (.75, (33, 113, 181)), (1, (8, 48, 107))],
    "YlGn": [(0, (255, 255, 229)), (.25, (217, 240, 163)), (.5, (120, 198, 121)),
             (.75, (35, 132, 67)), (1, (0, 69, 41))],
}


def gdal_env():
    import rasterio
    for var in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        os.environ.pop(var, None)
    return rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", AWS_NO_SIGN_REQUEST="YES",
                        GDAL_HTTP_MAX_RETRY="5", GDAL_HTTP_RETRY_DELAY="2", GDAL_HTTP_TIMEOUT="120")


def load_items(cid: str) -> list[dict]:
    cdir = OUT / cfg.collection_path(cid)
    items = []
    for p in cdir.rglob("*.json"):
        d = json.loads(p.read_text())
        if d.get("type") == "Feature":
            items.append(d)
    return items


def item_time(it: dict) -> str:
    p = it["properties"]
    return p.get("datetime") or p.get("start_datetime")


def pick(items: list[dict], key: str) -> list[dict]:
    """The newest item at each distinct footprint, oldest first."""
    newest: dict[tuple, dict] = {}
    for it in items:
        if key not in it["assets"]:
            continue
        b = it["bbox"]
        b = [b[0], b[1], b[3], b[4]] if len(b) == 6 else b
        place = tuple(round(v, 2) for v in b)
        if place not in newest or (item_time(it), it["id"]) > (item_time(newest[place]), newest[place]["id"]):
            newest[place] = it
    return sorted(newest.values(), key=lambda it: (item_time(it), it["id"]))


def merc(lon: float, lat: float) -> tuple[float, float]:
    lat = max(min(lat, 85.0511), -85.0511)
    x = math.radians(lon) * 6378137.0
    y = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * 6378137.0
    return x, y


def local(href: str) -> str:
    """A COG copy this mirror made is read from staging/, where
    tools/convert_cogs.py wrote it, so the overview does not wait on the
    upload."""
    if href.startswith(cfg.COG_COPIES):
        p = ROOT / "staging" / "data" / "cog" / href[len(cfg.COG_COPIES):]
        if p.exists():
            return str(p)
    return href


def native_m(href: str) -> float:
    """A file's pixel size in metres (at its centre, for degrees)."""
    import rasterio
    with rasterio.open(local(href)) as src:
        r = src.res[0]
        if src.crs and src.crs.is_geographic:
            lat = (src.bounds.bottom + src.bounds.top) / 2
            r = r * 111_320 * math.cos(math.radians(lat))
        return r


def grid(items: list[dict], finest: float):
    """The mosaic's Web Mercator transform and shape: MAX_SIDE pixels on
    the long side, never finer than the finest file drawn, and SPARSE_M
    for sites spread over continents."""
    from rasterio.transform import from_origin
    bbs = []
    for it in items:
        b = it["bbox"]
        bbs.append([b[0], b[1], b[3], b[4]] if len(b) == 6 else b)
    w, s = merc(min(b[0] for b in bbs), min(b[1] for b in bbs))
    e, n = merc(max(b[2] for b in bbs), max(b[3] for b in bbs))
    long_side = max(e - w, n - s)
    res = long_side / MAX_SIDE
    if long_side > 2_000_000:   # sites on several continents
        res = SPARSE_M
    res = max(res, finest)
    width, height = max(1, math.ceil((e - w) / res)), max(1, math.ceil((n - s) / res))
    return from_origin(w, n, res, res), (height, width), res


def ramp(values, name: str):
    import numpy as np
    anchors = RAMPS[name]
    pos = np.array([a[0] for a in anchors])
    out = np.zeros(values.shape + (3,), dtype="uint8")
    for c in range(3):
        out[..., c] = np.interp(values, pos, [a[1][c] for a in anchors]).astype("uint8")
    return out


def render_file(href: str, c: dict, res_m: float, stats: dict):
    """(rgba uint8 [4, h, w], transform, crs) of one file, read at about
    res_m per pixel."""
    import numpy as np
    import rasterio
    from rasterio.enums import Resampling
    with rasterio.open(local(href)) as src:
        native = src.res[0]
        if src.crs and src.crs.is_geographic:
            lat = (src.bounds.bottom + src.bounds.top) / 2
            native = native * 111_320 * math.cos(math.radians(lat))
        factor = max(1.0, res_m / native)
        h, w = max(1, int(src.height / factor)), max(1, int(src.width / factor))
        transform = src.transform * src.transform.scale(src.width / w, src.height / h)
        stretch, bands, cmap = c.get("stretch"), c.get("bands"), c.get("colormap")
        if cmap:
            data = src.read(1, out_shape=(h, w), resampling=Resampling.nearest,
                            masked=True).astype("float64")
            data = data * (src.scales[0] or 1.0) + (src.offsets[0] or 0.0)
            valid = ~np.ma.getmaskarray(data)
            if not valid.any():
                raise RuntimeError(f"{href} has no valid pixels")
            lo, hi = np.percentile(data.compressed(), [2, 98])
            stats.update(low=float(lo), high=float(hi))
            norm = np.clip((data.filled(lo) - lo) / ((hi - lo) or 1), 0, 1)
            rgb = ramp(norm, cmap).transpose(2, 0, 1)
            alpha = (valid * 255).astype("uint8")
        else:
            idx = list(bands) if bands else [1, 2, 3]
            data = src.read(idx, out_shape=(len(idx), h, w), resampling=Resampling.average,
                            masked=True)
            mask = src.dataset_mask(out_shape=(h, w), resampling=Resampling.nearest)
            if stretch:
                lo, hi = stretch
                rgb = np.clip((data.filled(0).astype("float64") - lo) / (hi - lo) * 255, 0, 255)
                rgb = rgb.astype("uint8")
            else:
                rgb = data.filled(0).astype("uint8")
            alpha = np.where(np.ma.getmaskarray(data).any(axis=0), 0, mask).astype("uint8")
        return np.concatenate([rgb, alpha[None]]), transform, src.crs


def build(cid: str, items: list[dict]) -> dict:
    import numpy as np
    import rasterio
    from rasterio.warp import Resampling, reproject
    c = cfg.COLLECTIONS[cid]
    key = c["overview"]
    chosen = pick(items, key)
    if not chosen:
        raise SystemExit(f"{cid}: no item has the overview asset {key}")
    finest = min(native_m(it["assets"][key]["href"]) for it in chosen)
    transform, shape, res = grid(chosen, finest)
    mosaic = np.zeros((4,) + shape, dtype="uint8")
    stats: dict = {}
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds
    for it in chosen:
        rgba, src_t, src_crs = render_file(it["assets"][key]["href"], c, res, stats)
        # Warp into the part of the mosaic the file covers, not all of it:
        # a mosaic of sites on several continents is mostly empty.
        h, w = rgba.shape[1:]
        bounds = transform_bounds(src_crs, "EPSG:3857", *rasterio.transform.array_bounds(h, w, src_t))
        win = from_bounds(*bounds, transform=transform)
        r0, c0 = max(math.floor(win.row_off) - 1, 0), max(math.floor(win.col_off) - 1, 0)
        r1 = min(math.ceil(win.row_off + win.height) + 1, shape[0])
        c1 = min(math.ceil(win.col_off + win.width) + 1, shape[1])
        if r1 <= r0 or c1 <= c0:
            continue
        sub_t = transform * transform.translation(c0, r0)
        tile = np.zeros((4, r1 - r0, c1 - c0), dtype="uint8")
        for b in range(4):
            reproject(rgba[b], tile[b], src_transform=src_t, src_crs=src_crs,
                      dst_transform=sub_t, dst_crs="EPSG:3857",
                      resampling=Resampling.nearest if b == 3 else Resampling.bilinear)
        on = tile[3] > 0
        view = mosaic[:, r0:r1, c0:c1]
        view[:, on] = tile[:, on]
    OVERVIEWS.mkdir(parents=True, exist_ok=True)
    out = OVERVIEWS / f"{cid}.tif"
    profile = {"driver": "COG", "dtype": "uint8", "count": 4, "height": shape[0],
               "width": shape[1], "crs": "EPSG:3857", "transform": transform,
               "compress": "DEFLATE", "blocksize": 512, "overview_resampling": "average"}
    with rasterio.open(out, "w", **profile) as dst:
        dst.write(mosaic)
        dst.colorinterp = [rasterio.enums.ColorInterp.red, rasterio.enums.ColorInterp.green,
                           rasterio.enums.ColorInterp.blue, rasterio.enums.ColorInterp.alpha]
    tiles(out, OVERVIEWS / f"{cid}.pmtiles")
    times = sorted(item_time(it) for it in chosen)
    return {"items": [it["id"] for it in chosen], "asset": key, "res_m": res,
            "start": times[0], "end": times[-1], "stretch": c.get("stretch"),
            "colormap": c.get("colormap"), "percentiles": stats or None}


def tiles(cog: Path, out: Path) -> None:
    """PNG raster tiles of the overview, in a PMTiles archive."""
    import pmtiles.convert
    with tempfile.TemporaryDirectory() as tmp:
        mb = Path(tmp) / "t.mbtiles"
        subprocess.run(["gdal_translate", "-q", "-of", "MBTiles", "-co", "TILE_FORMAT=PNG",
                        "-co", "RESAMPLING=BILINEAR", str(cog), str(mb)], check=True)
        subprocess.run(["gdaladdo", "-q", "-r", "average", str(mb), "2", "4", "8", "16",
                        "32", "64", "128", "256"], check=True)
        out.unlink(missing_ok=True)
        pmtiles.convert.mbtiles_to_pmtiles(str(mb), str(out), maxzoom=None)


def digest(cid: str, items: list[dict]) -> str:
    """What the overview depends on: the settings and each drawn file."""
    c = cfg.COLLECTIONS[cid]
    h = hashlib.sha256(json.dumps([c.get("overview"), c.get("stretch"), c.get("bands"),
                                   c.get("colormap"), MAX_SIDE, SPARSE_M]).encode())
    for it in pick(items, c["overview"]):
        a = it["assets"][c["overview"]]
        h.update(json.dumps([it["id"], a["href"], a.get("file:checksum")]).encode())
    return h.hexdigest()


def fetch_published(cid: str, d: str, get=None) -> bool:
    """Reuse the published overview of a collection whose drawn files did
    not change, so a fresh runner does not redraw it. The published sidecar
    must carry the same digest, and the two files must match the SHA-256
    it records. False when there is none to reuse."""
    if get is None:
        from fetch_upstream import get
    base = f"{cfg.PUBLIC_BASE}/{cfg.collection_path(cid)}"
    status, _, body = get(f"{cfg.PUBLIC_BASE}/_sources/overviews/{cid}.json")
    if status == 404:
        return False
    if status != 200:
        raise SystemExit(f"{cid}: published overview sidecar: HTTP {status}")
    info = json.loads(body)
    sums = info.pop("sha256", None) or {}
    if info.get("digest") != d or set(sums) != {"overview.tif", "overview.pmtiles"}:
        return False
    files = {}
    for name, want in sums.items():
        status, _, data = get(f"{base}/{name}")
        if status == 404:
            return False
        if status != 200:
            raise SystemExit(f"{cid}: published {name}: HTTP {status}")
        if hashlib.sha256(data).hexdigest() != want:
            raise SystemExit(f"{cid}: the published {name} does not match its sidecar's "
                             "SHA-256; something else wrote to the bucket")
        files[name] = data
    OVERVIEWS.mkdir(parents=True, exist_ok=True)
    (OVERVIEWS / f"{cid}.tif").write_bytes(files["overview.tif"])
    (OVERVIEWS / f"{cid}.pmtiles").write_bytes(files["overview.pmtiles"])
    (OVERVIEWS / f"{cid}.json").write_text(json.dumps(info, indent=2) + "\n")
    print(f"{cid}: published overview reused", flush=True)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("collections", nargs="*")
    args = ap.parse_args()
    todo = args.collections or [c for c, v in cfg.COLLECTIONS.items() if v.get("overview")]
    with gdal_env():
        for cid in todo:
            items = load_items(cid)
            if not items:
                # A single-file collection keeps its one scene in the build
                # report, not as item JSON.
                items = json.loads((ROOT / "build" / "single-file-items.json").read_text())[cid]
            d = digest(cid, items)
            meta = OVERVIEWS / f"{cid}.json"
            if not args.force and meta.exists() and json.loads(meta.read_text()).get("digest") == d \
                    and (OVERVIEWS / f"{cid}.tif").exists():
                print(f"{cid}: unchanged", flush=True)
                continue
            if not args.force and fetch_published(cid, d):
                continue
            info = build(cid, items)
            info["digest"] = d
            meta.write_text(json.dumps(info, indent=2) + "\n")
            print(f"{cid}: {len(info['items'])} files at {info['res_m']:.1f} m", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
