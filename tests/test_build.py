#!/usr/bin/env python3
"""Offline checks of tools/build.py's item rewrite.

Covers: projection v1 `proj:epsg` becomes v2 `proj:code`; raster v1
`raster:bands` become STAC 1.1 `bands` with the raster-only fields
prefixed and the eo band names copied in; a 3D bbox gives a 2D extent;
the MD5 multihash prefix; the asset key loses the item id prefix; and the
stamper's choices: an MD5 from the asset table, a COG type only after the
check passed, a COG copy with the original kept as a `-source` asset, the
SpaceNet 7 label key repaired from the bucket listing, a TIFF-typed href
that names another file dropped, and a missing file dropped.

Run: python3 tests/test_build.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build  # noqa: E402
import site_config as cfg  # noqa: E402

errors: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        errors.append(msg)


p = {"proj:epsg": 32612, "proj:shape": [1, 2]}
build.upgrade_proj(p)
check(p == {"proj:code": "EPSG:32612", "proj:shape": [1, 2]}, f"proj v2: {p}")
p = {"proj:epsg": None}
build.upgrade_proj(p)
check(p == {}, "a null proj:epsg is dropped")

a = {"raster:bands": [{"data_type": "uint16", "scale": 0.01, "nodata": 0}],
     "eo:bands": [{"name": "red", "description": "Red"}]}
check(build.upgrade_raster(a), "a band with scale needs the raster extension")
check(a.get("bands") == [{"name": "red", "description": "Red", "data_type": "uint16",
                          "raster:scale": 0.01, "nodata": 0}] and "raster:bands" not in a,
      f"raster v2 bands: {a}")
a = {"raster:bands": [{"data_type": "float32", "statistics": {"minimum": 1}}]}
check(not build.upgrade_raster(a) and a["bands"][0]["statistics"] == {"minimum": 1},
      "common band fields alone do not declare the raster extension")
check(not build.upgrade_raster({}), "no bands, nothing to do")

check(build.bbox2d([1, 2, 0, 3, 4, 9]) == [1, 2, 3, 4], "3D bbox to 2D")
check(build.bbox2d([1, 2, 3, 4]) == [1, 2, 3, 4], "2D bbox unchanged")
ext = build.extent([{"bbox": [1, 2, 0, 3, 4, 9], "properties": {"datetime": "2020-01-01T00:00:00Z"}},
                    {"bbox": [0, 1, 2, 3], "properties": {"datetime": "2021-01-01T00:00:00Z"}}])
check(ext["spatial"]["bbox"][0] == [0, 1, 3, 4], f"extent of mixed bboxes: {ext['spatial']}")
check(build.MD5_PREFIX == "d50110", "MD5 multihash: d5 01 varint code, 10 length")
check(build.asset_key("20220221_145102_07_2457", "20220221_145102_07_2457_3B_Visual_tif")
      == "3B_Visual_tif", "the item id prefix is stripped from an asset key")

GCS = "https://storage.googleapis.com/open-cogs/planet-stac/x/"
st = build.Stamper.__new__(build.Stamper)
st.assets = {
    GCS + "a.tif": {"href": GCS + "a.tif", "status": 200, "size": 10, "md5": "ab" * 16, "etag": "e1"},
    GCS + "b.tif": {"href": GCS + "b.tif", "status": 200, "size": 20, "md5": "cd" * 16, "etag": "e2"},
    GCS + "c.tif": {"href": GCS + "c.tif", "status": 200, "size": 30, "md5": "ef" * 16, "etag": "e3"},
    GCS + "gone.tif": {"href": GCS + "gone.tif", "status": 404, "size": None, "md5": None, "etag": None},
}
st.cogs = {GCS + "a.tif": {"etag": "e1", "is_cog": True},
           GCS + "b.tif": {"etag": "e2", "is_cog": False},
           GCS + "c.tif": {"etag": "e3", "is_cog": False}}
st.converted = {GCS + "b.tif": {"etag": "e2", "cog_href": cfg.COG_COPIES + "b.tif",
                                "cog_size": 25, "cog_md5": "12" * 16}}
SN7 = build.SN7_HTTPS + cfg.SN7_PREFIX
st.sn7 = {cfg.SN7_PREFIX + "L/x_Buildings.geojson": {"etag": "9f" * 16, "size": 7}}
st.dropped, st.mislinked, st.relinked, st.not_cog = [], [], [], []
st.no_checksum = st.copies = 0
tif = {"type": cfg.GEOTIFF_TYPE, "roles": ["data"], "title": "T", "description": "D"}

out = st.stamp("I", "sr", dict(tif, href=GCS + "a.tif"), GCS)
check(out["sr"]["type"] == cfg.COG_TYPE and out["sr"]["file:checksum"] == "d50110" + "ab" * 16
      and out["sr"]["file:size"] == 10, f"a checked COG: {out}")
out = st.stamp("I", "sr", dict(tif, href=GCS + "b.tif"), GCS)
check(out["sr"]["href"] == cfg.COG_COPIES + "b.tif" and out["sr"]["type"] == cfg.COG_TYPE
      and out["sr-source"]["roles"] == ["source"] and out["sr-source"]["href"] == GCS + "b.tif",
      f"a COG copy and its source: {out}")
out = st.stamp("I", "sr", dict(tif, href=GCS + "c.tif"), GCS)
check(out["sr"]["type"] == cfg.GEOTIFF_TYPE and "source" in out["sr"]["roles"]
      and st.not_cog == [GCS + "c.tif"], f"no copy yet: typed GeoTIFF, source role: {out}")
check(st.stamp("I", "sr", dict(tif, href=GCS + "gone.tif"), GCS) == {} and st.dropped,
      "a missing file is dropped")
check(st.stamp("I", "udm2", dict(tif, href=GCS + "meta.xml"), GCS) == {} and st.mislinked,
      "a TIFF-typed href to an XML file is dropped")
out = st.stamp("I", "labels", {"href": SN7 + "L/x.tif_Buildings.geojson", "roles": ["labels"]},
               SN7)
check(out.get("labels", {}).get("href") == SN7 + "L/x_Buildings.geojson"
      and out["labels"]["file:checksum"] == "d50110" + "9f" * 16 and st.relinked,
      f"the SpaceNet label key is repaired from the listing: {out}")

for e in errors:
    print(f"error  {e}")
if errors:
    raise SystemExit(1)
print("OK: the item rewrite upgrades extensions and stamps assets as documented")
