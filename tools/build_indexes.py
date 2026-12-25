#!/usr/bin/env python3
"""Write each collection's derived files next to its collection.json.

    .venv/bin/python tools/build_indexes.py

Run it after tools/build.py and tools/overviews.py. Per collection in
build/catalog/ it writes:

- items.parquet: every item JSON as one stac-geoparquet row (PORTO-FMT-040),
  with absolute links. The item JSON stays normative; the build checks one
  row per item. A single-file collection has no items and no index.
- footprints.pmtiles: one polygon and one centre point per item, in the
  layers "footprints" and "centres", which the styles read.
- overview.tif and overview.pmtiles: copied from build/overviews/ when
  tools/overviews.py built them from the current files, and declared as
  the collection's overview asset and raster tiles.
- styles/*.json: MapLibre styles. The default draws the overview tiles
  under the footprint outlines; another colours the footprints by date
  when they span two or more years or months.

Then it sets file:size and file:checksum on every asset the collection
hosts itself. Needs stac-geoparquet, pyarrow and shapely (requirements.txt)
and tippecanoe on PATH.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin

import pyarrow.parquet as pq
from shapely import force_2d
from shapely.geometry import mapping, shape
from stac_geoparquet.arrow import parse_stac_items_to_arrow, to_parquet

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import overviews  # noqa: E402
import site_config as cfg  # noqa: E402

OUT = ROOT / "build" / "catalog"
OVERVIEWS = ROOT / "build" / "overviews"
CHANGES = ROOT / "build" / "sync-collections.json"
SINGLE_FILE_ITEMS = ROOT / "build" / "single-file-items.json"
STYLE_TYPE = "application/vnd.mapbox.style+json"
PMTILES_TYPE = "application/vnd.pmtiles"

# Colours for the footprints by date: one palette per collection, so two
# collections side by side do not look like one. Each is distinguishable
# for the common colour-vision deficiencies (ColorBrewer qualitative sets).
PALETTES = [
    ["#1b9e77", "#d95f02", "#7570b3", "#e7298a", "#66a61e", "#e6ab02"],
    ["#e41a1c", "#377eb8", "#4daf4a", "#984ea3", "#ff7f00", "#a65628"],
    ["#66c2a5", "#fc8d62", "#8da0cb", "#e78ac3", "#a6d854", "#ffd92f"],
    ["#a6cee3", "#1f78b4", "#b2df8a", "#33a02c", "#fb9a99", "#e31a1c"],
]
OUTLINE = "#ffcc00"

COLUMN_NOTES = {
    "id": "Item id, from Planet's STAC (SpaceNet's for SpaceNet 7).",
    "collection": "This mirror's collection id.",
    "geometry": "Footprint, WGS 84.",
    "bbox": "Bounding box, WGS 84, 2D (an item JSON with a 3D bbox keeps its heights).",
    "datetime": "Acquisition time, UTC.",
    "start_datetime": "Start of the acquisition interval, UTC.",
    "end_datetime": "End of the acquisition interval, UTC.",
    "assets": "The item's files, keyed by asset key, with href, type, roles, "
              "file:size and file:checksum.",
    "links": "The item's links, absolute; canonical is the upstream item.",
    "stac_extensions": "Schemas the item declares.",
    "stac_version": "STAC version.",
    "type": "Always Feature.",
}


def column_note(name: str) -> str:
    if name in COLUMN_NOTES:
        return COLUMN_NOTES[name]
    if name.startswith("pl:"):
        return "Planet's own property (Planet STAC extension), passed through."
    return "An item property from Planet's STAC, passed through."


def load_items(cdir: Path) -> list[tuple[Path, dict]]:
    """(path, item) for every item JSON under the collection, by id."""
    out = []
    for p in cdir.rglob("*.json"):
        if p.name in ("collection.json", "catalog.json") or p.parent.name == "styles":
            continue
        d = json.loads(p.read_text())
        if d.get("type") == "Feature":
            out.append((p, d))
    return sorted(out, key=lambda pi: pi[1]["id"])


def absolute_links(path: Path, item: dict) -> dict:
    """A copy of the item whose links resolve from anywhere, plus a self
    link: a row of items.parquet sits far from the item's own directory."""
    base = f"{cfg.PUBLIC_BASE}/{path.relative_to(OUT).as_posix()}"
    out = dict(item)
    links = [{"rel": "self", "href": base, "type": "application/geo+json"}]
    for link in item["links"]:
        link = dict(link)
        if "://" not in link["href"]:
            link["href"] = urljoin(base, link["href"])
        links.append(link)
    out["links"] = links
    # stac-geoparquet cannot mix 2D and 3D bboxes in one column, and the
    # Open SkySat 3D items have 3D ones (with heights). The index keeps the
    # 2D part; the item JSON keeps Planet's bbox.
    b = item.get("bbox")
    if b and len(b) == 6:
        out["bbox"] = [b[0], b[1], b[3], b[4]]
    return out


def write_items_parquet(cdir: Path, items: list[tuple[Path, dict]]) -> pq.ParquetFile:
    out = cdir / "items.parquet"
    table = parse_stac_items_to_arrow([absolute_links(p, i) for p, i in items])
    to_parquet(table, out)
    pf = pq.ParquetFile(out)
    if pf.metadata.num_rows != len(items):
        raise SystemExit(f"{out}: {pf.metadata.num_rows} rows for {len(items)} items")
    return pf


def describe_table(coll: dict, pf: pq.ParquetFile) -> None:
    """The item index's columns, read from the file written, on its asset
    and on the collection (table extension)."""
    columns = [{"name": f.name, "type": str(f.type).split("<")[0],
                "description": column_note(f.name)} for f in pf.schema_arrow]
    for obj in (coll["assets"]["items"], coll):
        obj["table:row_count"] = pf.metadata.num_rows
        obj["table:primary_geometry"] = "geometry"
        obj["table:columns"] = columns
    if cfg.TABLE_EXT not in coll["stac_extensions"]:
        coll["stac_extensions"].append(cfg.TABLE_EXT)


def when(it: dict) -> str:
    p = it["properties"]
    return p.get("datetime") or p.get("start_datetime")


def tile_properties(it: dict) -> dict:
    t = when(it)
    return {"id": it["id"], "datetime": t, "year": t[:4], "month": t[:7]}


def write_footprints(cdir: Path, items: list[tuple[Path, dict]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        polys, points = Path(tmp) / "footprints.geojsonl", Path(tmp) / "centres.geojsonl"
        with polys.open("w") as fp, points.open("w") as fc:
            for _, it in items:
                props = tile_properties(it)
                # 2D: the Open SkySat point cloud footprints carry heights.
                geom = force_2d(shape(it["geometry"]))
                fp.write(json.dumps({"type": "Feature", "properties": props,
                                     "geometry": mapping(geom)}) + "\n")
                fc.write(json.dumps({"type": "Feature", "properties": props,
                                     "geometry": mapping(geom.representative_point())}) + "\n")
        # Relative paths in a temp dir: tippecanoe records its command line,
        # so the same items give the same bytes.
        subprocess.run([
            "tippecanoe", "-q", "--force", "-o", "footprints.pmtiles",
            "-Z0", "-z14", "-r1", "--no-feature-limit", "--no-tile-size-limit",
            "-L", f"footprints:{polys.name}", "-L", f"centres:{points.name}",
        ], check=True, cwd=tmp)
        shutil.move(Path(tmp) / "footprints.pmtiles", cdir / "footprints.pmtiles")


def add_overview(cid: str, cdir: Path, coll: dict, items: list[dict]) -> bool:
    """Copy the overview in when it was built from the current files."""
    tif, meta = OVERVIEWS / f"{cid}.tif", OVERVIEWS / f"{cid}.json"
    if not (tif.exists() and meta.exists()):
        print(f"warning: {cid}: no overview; run tools/overviews.py", file=sys.stderr)
        return False
    info = json.loads(meta.read_text())
    if info.get("digest") != overviews.digest(cid, items):
        print(f"warning: {cid}: the overview is stale; run tools/overviews.py", file=sys.stderr)
        return False
    shutil.copy2(tif, cdir / "overview.tif")
    shutil.copy2(OVERVIEWS / f"{cid}.pmtiles", cdir / "overview.pmtiles")
    # The sidecar, published with the SHA-256 of both files, lets the next
    # sync reuse this overview (tools/overviews.py, fetch_published).
    (OUT / "_sources" / "overviews").mkdir(parents=True, exist_ok=True)
    sidecar = dict(info, sha256={
        name: hashlib.sha256((cdir / name).read_bytes()).hexdigest()
        for name in ("overview.tif", "overview.pmtiles")})
    (OUT / "_sources" / "overviews" / f"{cid}.json").write_text(
        json.dumps(sidecar, indent=2) + "\n")
    c = cfg.COLLECTIONS[cid]
    res = round(info["res_m"], 1)
    n = len(info["items"])
    if c.get("colormap"):
        lo, hi = info["percentiles"]["low"], info["percentiles"]["high"]
        how = (f"band 1 (scale applied) through the {c['colormap']} colour ramp from "
               f"{lo:g} to {hi:g}, the 2nd and 98th percentiles of the valid pixels")
    elif c.get("stretch"):
        b = ", ".join(str(x) for x in c["bands"])
        how = (f"bands {b} as red, green and blue, stretched linearly from "
               f"{c['stretch'][0]} to {c['stretch'][1]}")
    else:
        how = "the RGB bands as they are"
    span = info["start"] if info["start"] == info["end"] else f"{info['start']} to {info['end']}"
    files = "one file" if n == 1 else f"the newest file at each of {n} places"
    coll["assets"]["overview"] = {
        "href": "./overview.tif", "type": cfg.COG_TYPE,
        "title": f"Overview, {res:g} m per pixel",
        "description": (f"A preview, not data: the `{info['asset']}` asset of {files}, "
                        f"drawn as {how}, warped to Web Mercator at {res:g} m per pixel, "
                        "as 8-bit RGBA (transparency in band 4). `overview.pmtiles` "
                        f"beside it holds the same pixels ({span}) as PNG web map tiles "
                        "for the default style."),
        "roles": ["visual", "overview"],
        "gsd": res,
        "start_datetime": info["start"], "end_datetime": info["end"],
    }
    # overview.pmtiles, the same pixels as raster tiles, is read by the
    # default style only. It is not an asset or a rel:pmtiles link: the
    # Portolan rules for PMTiles (PTL-AST-009, PTL-VIZ-003) describe vector
    # tiles derived from GeoParquet, which raster tiles are not.
    return True


def date_field(items: list[dict]) -> str | None:
    for f in ("year", "month"):
        if len({tile_properties(it)[f] for it in items}) >= 2:
            return f
    return None


def styles(cid: str, coll: dict, items: list[dict], has_overview: bool,
           sparse: bool) -> list[str]:
    """The collection's styles, default first."""
    base = f"pmtiles://{cfg.PUBLIC_BASE}/{cfg.collection_path(cid)}"
    attribution = cfg.attribution(cid)
    name = cfg.COLLECTIONS[cid]["name"]
    out = []
    vector = {"type": "vector", "url": f"{base}/footprints.pmtiles", "attribution": attribution}
    outline = {"id": "footprint-outline", "type": "line", "source": "footprints",
               "source-layer": "footprints",
               "paint": {"line-color": OUTLINE, "line-width": 1.2}}
    if has_overview:
        doc = {"version": 8, "name": f"Overview, {name}",
               "metadata": {"description": "The overview image, with the item footprints outlined."},
               "sources": {"overview": {"type": "raster", "url": f"{base}/overview.pmtiles",
                                        "tileSize": 256, "attribution": attribution}},
               "layers": [{"id": "overview", "type": "raster", "source": "overview"}]}
        if items:
            doc["sources"]["footprints"] = vector
            doc["layers"].append(outline)
        out.append(("overview", "Overview image", doc["metadata"]["description"], doc))
    field = date_field(items) if items else None
    if field:
        values = sorted({tile_properties(it)[field] for it in items})
        pal = PALETTES[list(cfg.COLLECTIONS).index(cid) % len(PALETTES)]
        color: list = ["match", ["get", field]]
        for i, v in enumerate(values):
            color += [v, pal[i % len(pal)]]
        color.append("#bdbdbd")
        desc = (f"Item footprints coloured by acquisition {field}, "
                f"{values[0]} to {values[-1]}." +
                (" Colours repeat after six values." if len(values) > len(pal) else ""))
        doc = {"version": 8, "name": f"Footprints by {field}, {name}",
               "metadata": {"description": desc,
                            "legend": [{"value": v, "color": pal[i % len(pal)]}
                                       for i, v in enumerate(values)]},
               "sources": {"footprints": vector},
               "layers": [
                   {"id": "footprint-fill", "type": "fill", "source": "footprints",
                    "source-layer": "footprints",
                    "paint": {"fill-color": color, "fill-opacity": 0.35}},
                   {"id": "footprint-line", "type": "line", "source": "footprints",
                    "source-layer": "footprints",
                    "paint": {"line-color": color, "line-width": 1.2}},
                   {"id": "footprint-centre", "type": "circle", "source": "footprints",
                    "source-layer": "centres", "maxzoom": 8,
                    "paint": {"circle-color": color, "circle-radius": 5,
                              "circle-stroke-color": "#252525", "circle-stroke-width": 0.8}},
               ]}
        out.append((f"by-{field}", f"Footprints by {field}", desc, doc))
    elif items:
        desc = "Item footprints, outlined."
        doc = {"version": 8, "name": f"Footprints, {name}", "metadata": {"description": desc},
               "sources": {"footprints": vector},
               "layers": [{"id": "footprint-fill", "type": "fill", "source": "footprints",
                           "source-layer": "footprints",
                           "paint": {"fill-color": OUTLINE, "fill-opacity": 0.25}},
                          {**outline, "paint": {"line-color": "#b8860b", "line-width": 1.5}},
                          {"id": "footprint-centre", "type": "circle", "source": "footprints",
                           "source-layer": "centres", "maxzoom": 8,
                           "paint": {"circle-color": OUTLINE, "circle-radius": 5,
                                     "circle-stroke-color": "#252525", "circle-stroke-width": 0.8}}]}
        out.append(("footprints", "Footprints", desc, doc))
    if out and out[0][0] == "overview" and len(out) > 1 and sparse:
        # Sites on several continents: at world scale each one is a few
        # pixels of overview, so the footprints style leads.
        out = out[1:] + out[:1]
    sdir = OUT / cfg.collection_path(cid) / "styles"
    shutil.rmtree(sdir, ignore_errors=True)
    sdir.mkdir(parents=True)
    result = []
    for i, (sid, title, desc, doc) in enumerate(out):
        (sdir / f"{sid}.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        coll["assets"][f"style-{sid}"] = {
            "href": f"./styles/{sid}.json", "type": STYLE_TYPE, "title": title,
            "description": desc, "roles": ["style", "default"] if i == 0 else ["style"],
        }
        result.append(sid)
    return result


def tile_links(coll: dict, has_items: bool, has_overview: bool) -> None:
    coll["links"] = [x for x in coll["links"] if x["rel"] != "pmtiles"]
    if has_items:
        coll["links"].append({"rel": "pmtiles", "href": "./footprints.pmtiles",
                              "type": PMTILES_TYPE, "title": "Item footprints and centres (PMTiles)",
                              "pmtiles:layers": ["footprints", "centres"]})
        if cfg.WEB_MAP_EXT not in coll["stac_extensions"]:
            coll["stac_extensions"].append(cfg.WEB_MAP_EXT)


def stamp_assets(cdir: Path, coll: dict) -> None:
    """file:size and file:checksum (SHA-256 multihash) on the collection's
    own files."""
    for asset in coll["assets"].values():
        href = asset["href"]
        if "://" in href:
            continue
        f = cdir / href
        if not f.exists():
            # Only before the first tools/thumbnails.sh run; tests/test_links.py
            # fails on the missing file, so it cannot be published.
            print(f"warning: {cdir.name}: asset {href} is missing", file=sys.stderr)
            continue
        data = f.read_bytes()
        asset["file:size"] = len(data)
        asset["file:checksum"] = "1220" + hashlib.sha256(data).hexdigest()


def main() -> int:
    changes = json.loads(CHANGES.read_text())
    single = json.loads(SINGLE_FILE_ITEMS.read_text())
    done = 0
    for cid in cfg.COLLECTIONS:
        cdir = OUT / cfg.collection_path(cid)
        path = cdir / "collection.json"
        coll = json.loads(path.read_text())
        pairs = load_items(cdir)
        items = [it for _, it in pairs]
        if cfg.single_file(cid):
            if pairs:
                raise SystemExit(f"{cid} is single-file but has {len(pairs)} item files")
            source_items = single[cid]
        else:
            if len(pairs) != changes[cid]["items"]:
                raise SystemExit(f"{cid}: {len(pairs)} item files, the build made {changes[cid]['items']}")
            describe_table(coll, write_items_parquet(cdir, pairs))
            write_footprints(cdir, pairs)
            source_items = items
        has_overview = bool(cfg.COLLECTIONS[cid].get("overview")) and \
            add_overview(cid, cdir, coll, source_items)
        tile_links(coll, bool(items), has_overview)
        sparse = has_overview and coll["assets"]["overview"]["gsd"] >= overviews.SPARSE_M
        styles(cid, coll, items, has_overview, sparse)
        stamp_assets(cdir, coll)
        path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")
        print(f"{cid}: {len(items)} items, overview {'yes' if has_overview else 'no'}", flush=True)
        done += 1
    if done != len(changes):
        raise SystemExit(f"indexed {done} collections, the build made {len(changes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
