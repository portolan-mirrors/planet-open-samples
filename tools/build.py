#!/usr/bin/env python3
"""Build the published catalog in build/catalog/ from Planet's open STAC.

    python3 tools/fetch_upstream.py   # sources/: STAC JSON, asset sizes and MD5s
    python3 tools/cog_check.py        # sources/cogs.parquet
    python3 tools/convert_cogs.py     # COG copies of the GeoTIFFs that fail the check
    python3 tools/build.py            # build/catalog/: STAC JSON and docs
    python3 tools/overviews.py        # overview COGs and raster tiles
    python3 tools/build_indexes.py    # items.parquet, footprints.pmtiles, styles

Planet's root lists eight samples. This build mirrors five of them as the
groups and collections in tools/site_config.py, and names the others in the
root README with the reason (site_config.EXCLUDED, RAPIDAI4EO). Planet nests
collections inside collections in places (Open SkySat); a Portolan
collection never contains another (PORTO-CORE-014), so each upstream site
becomes one collection here and its stereo catalog's items join it.

A collection with 20 or more items groups them into year, month and part
subcatalogs, so no catalog lists 20 or more children (PORTO-CORE-078).

The build fails before writing anything when:

- an upstream document that holds items is not mapped to a collection
  (a new sample needs a licence review first);
- a mapped upstream document has gone;
- an item id repeats inside one collection;
- the built item count differs from the upstream item links.

Assets that point at files that do not exist are dropped from the item and
listed in build/build-report.json and the root README. The SpaceNet 7
training labels are the exception: their hrefs name keys the bucket lacks,
and the build points them at the key the bucket does hold, which the
listing confirms. The standard library only, plus pyarrow for the tables.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import site_config as cfg  # noqa: E402
import docs  # noqa: E402

SOURCES = ROOT / "sources"
SRC = SOURCES / "upstream"
ASSET_TABLE = SOURCES / "assets.parquet"
COG_TABLE = SOURCES / "cogs.parquet"
CONVERTED_TABLE = SOURCES / "converted.parquet"
SN7_LISTING = SOURCES / "sn7_listing.json"
FETCHED = SOURCES / "fetched_at.txt"
TRACKED = ROOT / "catalog"
OUT = ROOT / "build" / "catalog"
SINGLE_FILE_ITEMS = ROOT / "build" / "single-file-items.json"
REPORT = ROOT / "build" / "build-report.json"
CHANGES = ROOT / "build" / "sync-collections.json"
STATE = ROOT / "sync" / "state.json"
# Tables published beside the catalog, so a fresh checkout or a CI runner
# can start from them (tools/fetch_upstream.py reads them back).
PUBLISHED_TABLES = (ASSET_TABLE, COG_TABLE, CONVERTED_TABLE)
TABLE_DIR = "_sources"

# Multihash for MD5: code 0xd5 as an unsigned varint (d5 01), length 16 (10).
MD5_PREFIX = "d50110"
PROJ_EXT_RE = re.compile(r"https://stac-extensions\.github\.io/projection/v1\.\d+\.\d+/schema\.json")
PROJ_EXT = "https://stac-extensions.github.io/projection/v2.0.0/schema.json"
# Corrections to upstream geometry, each one reported in the root README.
# Planet's San Francisco point cloud item carries the SP Crater footprint
# (Arizona); its DSM item, made from the same stereo frames, has the San
# Francisco footprint, so the point cloud takes that one.
GEOMETRY_FROM = {("skysat-san-francisco", "san-francisco-3d-copc"): "san-francisco-3d-dsm"}
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
MAX_CHILDREN = 19
SN7_HTTPS = "https://spacenet-dataset.s3.amazonaws.com/"
# Upstream item links kept (made absolute). `via` is dropped: it points at
# Planet's Data API, which needs a Planet account.
KEPT_RELS = ("about", "alternate", "derived_from", "source", "3d-tiles")


def load(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def json_text(obj: dict) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json_text(obj), encoding="utf-8")


def fail(msg: str) -> None:
    raise SystemExit(f"build failed: {msg}")


def links(doc: dict, rel: str) -> list[dict]:
    return [x for x in doc.get("links", []) if x.get("rel") == rel]


def upstream_path(base: str, href: str) -> str:
    """The path under the STAC root that a link in the document at base
    points at."""
    url = urljoin(cfg.UPSTREAM_STAC + base, href)
    if not url.startswith(cfg.UPSTREAM_STAC):
        fail(f"{base} links outside Planet's STAC: {href}")
    return url[len(cfg.UPSTREAM_STAC):]


def read_table(path: Path, key: str) -> dict[str, dict]:
    if not path.exists():
        return {}
    import pyarrow.parquet as pq
    return {r[key]: r for r in pq.read_table(path).to_pylist()}


# --------------------------------------------------------------------------
# Read upstream
# --------------------------------------------------------------------------

def read_upstream() -> tuple[dict[str, list[tuple[str, dict]]], dict]:
    """Each mirrored collection's (upstream item path, item) pairs."""
    mapped = {src: cid for cid, c in cfg.COLLECTIONS.items() for src in c["sources"]}
    holders = {}
    for path in sorted(SRC.rglob("*.json")):
        rel = path.relative_to(SRC).as_posix()
        doc = load(path)
        if doc.get("type") in ("Catalog", "Collection") and links(doc, "item"):
            holders[rel] = doc
    unmapped = sorted(set(holders) - set(mapped))
    if unmapped:
        fail(f"upstream documents hold items but map to no collection: {unmapped}; "
             "review the sample and add it to tools/site_config.py")
    gone = sorted(set(mapped) - set(holders))
    if gone:
        fail(f"upstream no longer has {gone}; a maintainer decides what that means")
    by_coll: dict[str, list[tuple[str, dict]]] = {}
    links_total = 0
    for cid, c in cfg.COLLECTIONS.items():
        pairs, seen = [], set()
        for src in c["sources"]:
            for link in links(holders[src], "item"):
                links_total += 1
                ipath = upstream_path(src, link["href"])
                if not (SRC / ipath).exists():
                    fail(f"{src} links {ipath}, which was not fetched")
                item = load(SRC / ipath)
                iid = item.get("id")
                if item.get("type") != "Feature" or not isinstance(iid, str) \
                        or not ID_RE.fullmatch(iid):
                    fail(f"{ipath} is not a STAC item with a plain id")
                if iid in seen:
                    fail(f"item {iid} appears twice in {cid}")
                seen.add(iid)
                pairs.append((ipath, item))
        by_coll[cid] = pairs
    return by_coll, {"upstream item links": links_total}


# --------------------------------------------------------------------------
# Items
# --------------------------------------------------------------------------

class Stamper:
    """Resolves each asset href, adds file:size, file:checksum and the
    media type, swaps in a COG copy where one exists, and counts what it
    dropped."""

    def __init__(self):
        self.assets = read_table(ASSET_TABLE, "href")
        self.cogs = read_table(COG_TABLE, "href")
        self.converted = read_table(CONVERTED_TABLE, "href")
        listing = json.loads(SN7_LISTING.read_text()) if SN7_LISTING.exists() else []
        self.sn7 = {r["key"]: r for r in listing}
        self.dropped: list[str] = []
        self.mislinked: list[str] = []
        self.relinked: list[str] = []
        self.no_checksum = 0
        self.not_cog: list[str] = []
        self.copies = 0

    def row(self, href: str) -> dict | None:
        r = self.assets.get(href)
        if r and r["status"] == 200:
            return r
        if href.startswith(SN7_HTTPS):
            key = href[len(SN7_HTTPS):]
            # Upstream names the labels `<image>.tif_Buildings.geojson`; the
            # bucket holds `<image>_Buildings.geojson`.
            fixed = key.replace(".tif_Buildings.geojson", "_Buildings.geojson")
            obj = self.sn7.get(fixed)
            if fixed != key and obj:
                etag = obj["etag"]
                return {"href": SN7_HTTPS + fixed, "status": 200, "size": obj["size"],
                        "md5": etag if re.fullmatch(r"[0-9a-f]{32}", etag) else None,
                        "etag": etag}
        return None

    def stamp(self, iid: str, key: str, asset: dict, base_url: str) -> dict[str, dict]:
        """The asset or assets that replace one upstream asset (none when
        its file does not exist)."""
        a = dict(asset)
        for f in ("file:checksum", "file:size"):
            a.pop(f, None)
        href = cfg.http_href(urljoin(base_url, a["href"]))
        if "tiff" in (a.get("type") or "") and not cfg.is_geotiff(href):
            # Planet's UDM2 asset of one Panama Bloom scene points at the
            # scene's metadata XML.
            self.mislinked.append(f"{iid} {key} {href}")
            return {}
        r = self.row(href)
        if r is None:
            self.dropped.append(f"{iid} {key} {href}")
            return {}
        if r["href"] != href:
            self.relinked.append(f"{iid} {key}")
        a["href"] = r["href"]
        a["file:size"] = r["size"]
        if r["md5"]:
            a["file:checksum"] = MD5_PREFIX + r["md5"]
        else:
            self.no_checksum += 1
        if not cfg.is_geotiff(a["href"]):
            return {key: a}
        cog = self.cogs.get(a["href"])
        if cog and cog["etag"] == r["etag"] and cog["is_cog"]:
            a["type"] = cfg.COG_TYPE
            return {key: a}
        a["type"] = cfg.GEOTIFF_TYPE
        copy = self.converted.get(a["href"])
        if copy and copy["etag"] == r["etag"]:
            # The COG copy is the data asset; the upstream file stays as the
            # source it was converted from (PORTO-FMT-002).
            self.copies += 1
            c = dict(a)
            c.update({"href": copy["cog_href"], "type": cfg.COG_TYPE,
                      "file:size": copy["cog_size"],
                      "file:checksum": MD5_PREFIX + copy["cog_md5"]})
            c["description"] = ((a.get("description") + " ") if a.get("description") else "") + \
                "A COG copy made by this mirror; the original GeoTIFF is the `" \
                + key + "-source` asset."
            src = dict(a)
            src["roles"] = ["source"]
            src["title"] = f"{docs.asset_title(key, a)}: original GeoTIFF (not cloud-optimized)"
            return {key: c, f"{key}-source": src}
        self.not_cog.append(a["href"])
        if "source" not in a.get("roles", []):
            a["roles"] = [*a.get("roles", []), "source"]
        return {key: a}


ROLE_GUESS = {"visual": ["data", "visual"], "visual:ortho_visual": ["data", "visual"],
              "mosaic": ["data", "visual"], "labels": ["data", "labels"],
              "metadata": ["metadata"]}


def upgrade_proj(obj: dict) -> None:
    """Projection extension v1 to v2: `proj:epsg` (an integer) becomes
    `proj:code` ("EPSG:<n>"); the other proj fields are the same."""
    if "proj:epsg" in obj:
        epsg = obj.pop("proj:epsg")
        if epsg is not None and "proj:code" not in obj:
            obj["proj:code"] = f"EPSG:{epsg}"


RASTER_EXT_RE = re.compile(r"https://stac-extensions\.github\.io/raster/v1\.\d+\.\d+/schema\.json")
# Raster v1 band fields and their v2 names. data_type, nodata, statistics
# and unit are common band fields in STAC 1.1 and keep their names.
RASTER_V2 = {"scale": "raster:scale", "offset": "raster:offset",
             "spatial_resolution": "raster:spatial_resolution",
             "bits_per_sample": "raster:bits_per_sample",
             "sampling": "raster:sampling", "histogram": "raster:histogram"}


def upgrade_raster(obj: dict) -> bool:
    """Raster extension v1 to v2: `raster:bands` becomes the STAC 1.1
    `bands` array, with the raster-only fields prefixed. The band names
    and descriptions of `eo:bands`, when the asset has them, are copied
    into the same bands. Returns whether a band kept a raster-only field,
    the only case that needs the extension declared (its schema requires
    one)."""
    bands = obj.pop("raster:bands", None)
    if not bands:
        return False
    eo = obj.get("eo:bands") or []
    out = []
    for i, b in enumerate(bands):
        nb = {}
        if i < len(eo):
            for f in ("name", "description"):
                if f in eo[i]:
                    nb[f] = eo[i][f]
        for f, v in b.items():
            nb[RASTER_V2.get(f, f)] = v
        out.append(nb)
    obj["bands"] = out
    return any(k.startswith("raster:") for b in out for k in b)


def asset_key(iid: str, key: str) -> str:
    """Planet University items prefix every asset key with the item id; the
    mirror drops the prefix so one key means one product in every item."""
    return key[len(iid) + 1:] if key.startswith(iid + "_") else key


def transform_item(cid: str, ipath: str, item: dict, st: Stamper) -> dict:
    iid = item["id"]
    base_url = cfg.UPSTREAM_STAC + ipath
    p = dict(item["properties"])
    if p.get("datetime") is None and not (p.get("start_datetime") and p.get("end_datetime")):
        fail(f"{ipath} has neither a datetime nor a start and end")
    exts = [cfg.FILE_EXT if e == cfg.FILE_EXT_OLD else PROJ_EXT if PROJ_EXT_RE.fullmatch(e) else e
            for e in item.get("stac_extensions", []) if not RASTER_EXT_RE.fullmatch(e)]
    upgrade_proj(p)
    has_raster = upgrade_raster(p)
    assets: dict[str, dict] = {}
    for key, asset in item["assets"].items():
        k = asset_key(iid, key)
        a = dict(asset)
        if not a.get("roles"):
            a["roles"] = ROLE_GUESS.get(k, ["data"])
        a.setdefault("title", docs.asset_title(k, a))
        a.setdefault("description", docs.asset_description(k))
        upgrade_proj(a)
        upgrade_raster(a)
        assets.update(st.stamp(iid, k, a, base_url))
    # Declared only when a kept asset (not one dropped above) still has a
    # raster-only band field.
    has_raster = has_raster or any(k.startswith("raster:") for a in assets.values()
                                   for b in a.get("bands", []) for k in b)
    if has_raster and cfg.RASTER_EXT not in exts:
        exts.append(cfg.RASTER_EXT)
    if cfg.FILE_EXT not in exts:
        exts.append(cfg.FILE_EXT)
    out_links = [
        {"rel": "root", "href": None, "type": "application/json", "title": cfg.CATALOG_TITLE},
        {"rel": "parent", "href": "../catalog.json", "type": "application/json"},
        {"rel": "collection", "href": None, "type": "application/json"},
        {"rel": "license", "href": cfg.LICENSES[cfg.COLLECTIONS[cid]["license"]][1],
         "type": "text/html", "title": cfg.LICENSES[cfg.COLLECTIONS[cid]["license"]][0]},
        {"rel": "canonical", "href": base_url, "type": "application/geo+json",
         "title": "Upstream STAC item (Planet)"},
    ]
    hrefs = {a["href"] for a in assets.values()} | {base_url}
    for link in item.get("links", []):
        if link.get("rel") not in KEPT_RELS:
            continue
        href = urljoin(base_url, link["href"])
        if href in hrefs:
            continue
        lk = dict(link, href=href)
        if href.startswith(cfg.UPSTREAM_STAC):
            lk.setdefault("type", "application/json")
            lk["title"] = (lk.get("title") or "Related STAC document") + " (Planet)"
        out_links.append(lk)
        hrefs.add(href)
    return {
        "type": "Feature", "stac_version": cfg.STAC_VERSION, "stac_extensions": exts,
        "id": iid, "geometry": item["geometry"], "bbox": item.get("bbox"),
        "properties": p, "links": out_links, "assets": assets, "collection": cid,
    }


def item_time(item: dict) -> str:
    p = item["properties"]
    return p.get("datetime") or p["start_datetime"]


def utc_date(t: str) -> str:
    when = datetime.fromisoformat(t.replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).strftime("%Y-%m-%d")


def items_digest(items: list[dict]) -> str:
    h = hashlib.sha256()
    for it in sorted(items, key=lambda i: i["id"]):
        h.update(json_text(it).encode())
    return h.hexdigest()


# --------------------------------------------------------------------------
# Subcatalog tree
# --------------------------------------------------------------------------

class Node:
    """A catalog in a collection's tree: its directory under the collection,
    a title, and either items or child nodes."""

    def __init__(self, path: str, title: str, items: list[dict]):
        self.path, self.title, self.items = path, title, items
        self.children: list[Node] = []


def sort_key(it: dict) -> tuple[str, str]:
    return (item_time(it), it["id"])


def split(node: Node, level: int) -> None:
    """Group a node's items one level deeper while it holds too many: by
    UTC year (level 0), then month (level 1), then into numbered parts in
    time order (level 2). A collection with one year goes straight to
    months."""
    if len(node.items) <= MAX_CHILDREN:
        node.items.sort(key=sort_key)
        return
    if level < 2:
        width = 4 if level == 0 else 7
        groups: dict[str, list[dict]] = defaultdict(list)
        for it in node.items:
            groups[utc_date(item_time(it))[:width]].append(it)
        if level == 0 and len(groups) == 1:
            split(node, 1)
            return
        for name in sorted(groups):
            seg = name if level == 0 else name[5:]
            path = f"{node.path}/{seg}" if node.path else seg
            node.children.append(Node(path, name, groups[name]))
    else:
        ordered = sorted(node.items, key=sort_key)
        n = -(-len(ordered) // MAX_CHILDREN)
        size = -(-len(ordered) // n)
        for i in range(n):
            part = ordered[i * size:(i + 1) * size]
            first, last = utc_date(item_time(part[0])), utc_date(item_time(part[-1]))
            title = (f"{first} to {last}" if first != last
                     else f"{first}, part {i + 1} of {n}")
            node.children.append(Node(f"{node.path}/part-{i + 1}".lstrip("/"), title, part))
    node.items = []
    if len(node.children) > MAX_CHILDREN:
        fail(f"{node.path or 'collection'}: {len(node.children)} children after grouping")
    for child in node.children:
        split(child, min(level + 1, 2))


def walk(node: Node):
    yield node
    for c in node.children:
        yield from walk(c)


# --------------------------------------------------------------------------
# Catalogs and collections
# --------------------------------------------------------------------------

def nav_links(rel_path: str) -> list[dict]:
    return [
        {"rel": "alternate", "href": cfg.browser_url(rel_path), "type": "text/html",
         "title": "Open in the Portolan data browser"},
        {"rel": "vcs", "href": cfg.REPO_URL, "type": "text/html", "title": "Source repository"},
        {"rel": "issues", "href": cfg.REPO_URL + "/issues", "type": "text/html",
         "title": "Report a problem"},
        {"rel": "about", "href": cfg.SOURCE_COOP_PAGE, "type": "text/html",
         "title": "Hosting page on Source Cooperative"},
    ]


def doc_links(kind: str) -> list[dict]:
    return [
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
         "title": f"{kind} README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
         "title": f"{kind} agent guide"},
    ]


def up(depth: int) -> str:
    return "../" * depth if depth else "./"


def bbox2d(b: list) -> list:
    """A 2D bbox; a 3D one is [w, s, zmin, e, n, zmax]."""
    return [b[0], b[1], b[3], b[4]] if len(b) == 6 else b


def extent(items: list[dict]) -> dict:
    bb = [bbox2d(it["bbox"]) for it in items if it.get("bbox")]
    times = sorted(t for it in items for t in (
        it["properties"].get("start_datetime") or it["properties"].get("datetime"),
        it["properties"].get("end_datetime") or it["properties"].get("datetime")) if t)
    first = times[0] if times else None
    last = times[-1] if times else None
    norm = [datetime.fromisoformat(t.replace("Z", "+00:00")) for t in (first, last) if t]
    iv = [n.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") for n in norm]
    return {"spatial": {"bbox": [[min(b[0] for b in bb), min(b[1] for b in bb),
                                  max(b[2] for b in bb), max(b[3] for b in bb)]]},
            "temporal": {"interval": [iv]}}


def summaries(items: list[dict]) -> dict:
    s = {}
    for k in ("constellation", "platform", "instruments", "pl:item_type", "gsd"):
        vals = set()
        for it in items:
            v = it["properties"].get(k)
            if isinstance(v, list):
                vals.update(v)
            elif v is not None:
                vals.add(v)
        if vals:
            s[k] = sorted(vals, key=str)
    return s


def item_assets(items: list[dict]) -> dict:
    """A template for each asset key that every item has."""
    keys = set.intersection(*(set(it["assets"]) for it in items))
    out = {}
    for k in sorted(keys):
        a = items[0]["assets"][k]
        t = {f: a[f] for f in ("title", "type", "roles") if f in a}
        if any(it["assets"][k].get("type") != a.get("type") for it in items):
            t.pop("type", None)
        out[k] = t
    return out


def catalog_doc(cid: str, node: Node, depth: int, updated: str) -> dict:
    """A year, month or part subcatalog; depth below the collection."""
    rel = f"{cfg.collection_path(cid)}/{node.path}/catalog.json"
    cdepth = cfg.collection_path(cid).count("/") + 1
    lk = [{"rel": "root", "href": f"{up(cdepth + depth)}catalog.json",
           "type": "application/json", "title": cfg.CATALOG_TITLE},
          {"rel": "parent", "href": "../collection.json" if depth == 1 else "../catalog.json",
           "type": "application/json"},
          {"rel": "self", "href": f"{cfg.PUBLIC_BASE}/{rel}", "type": "application/json"},
          *doc_links("Subcatalog"), *nav_links(rel)]
    for c in node.children:
        lk.append({"rel": "child", "href": f"./{c.path.rsplit('/', 1)[-1]}/catalog.json",
                   "type": "application/json", "title": c.title})
    for it in node.items:
        lk.append({"rel": "item", "href": f"./{it['id']}/{it['id']}.json",
                   "type": "application/geo+json", "title": docs.item_label(it)})
    return {"type": "Catalog", "stac_version": cfg.STAC_VERSION,
            "stac_extensions": [cfg.PORTOLAN_SCHEMA],
            "id": f"{cid}-{node.path.replace('/', '-')}",
            "title": f"{cfg.COLLECTIONS[cid]['name']}: {node.title}",
            "description": docs.subcatalog_description(cid, node),
            "links": lk,
            # The collection's: a subcatalog changes when its collection does.
            "updated": updated}


def index_asset() -> dict:
    return {
        "items": {
            "href": "./items.parquet", "type": "application/vnd.apache.parquet",
            "title": "Item index (stac-geoparquet, one row per item)",
            "description": "Every item of this collection as one GeoParquet row, "
                           "derived from the item JSON. The agent guide has DuckDB recipes.",
            "roles": ["collection-mirror"],
        },
    }


def single_file_assets(cid: str, items: list[dict]) -> dict:
    """The one data file of a one-scene collection, with the scene's time
    and projection on the asset, since there is no item to hold them."""
    if len(items) != 1:
        fail(f"{cid} is marked single_file but has {len(items)} items")
    it = items[0]
    data = {k: a for k, a in it["assets"].items() if "data" in a.get("roles", [])}
    if len(data) != 1:
        fail(f"{cid} is marked single_file but its item has {len(data)} data assets")
    key, a = next(iter(data.items()))
    a = dict(a)
    for f, v in it["properties"].items():
        if f == "datetime" or f.startswith(("proj:", "gsd")):
            a.setdefault(f, v)
    return {key: a}


def build_collection(cid: str, items: list[dict], tree: Node, ch: dict) -> dict:
    c = cfg.COLLECTIONS[cid]
    rel = f"{cfg.collection_path(cid)}/collection.json"
    depth = cfg.collection_path(cid).count("/") + 1
    lic_title, lic_url = cfg.LICENSES[c["license"]]
    upstream = cfg.UPSTREAM_STAC + c["upstream"]
    parent = ({"rel": "parent", "href": "../catalog.json", "type": "application/json",
               "title": cfg.GROUPS[c["group"]]["title"]} if c["group"] else
              {"rel": "parent", "href": "../catalog.json", "type": "application/json",
               "title": cfg.CATALOG_TITLE})
    lk = [
        {"rel": "root", "href": f"{up(depth)}catalog.json", "type": "application/json",
         "title": cfg.CATALOG_TITLE},
        parent,
        {"rel": "self", "href": f"{cfg.PUBLIC_BASE}/{rel}", "type": "application/json"},
        {"rel": "license", "href": lic_url, "type": "text/html", "title": lic_title},
        {"rel": "via", "href": cfg.UPSTREAM_BROWSER + c["upstream"], "type": "text/html",
         "title": "This sample in Planet's STAC browser"},
        {"rel": "canonical", "href": upstream, "type": "application/json",
         "title": "Upstream STAC document (Planet)"},
        *doc_links("Collection"),
        *nav_links(rel),
    ]
    for child in tree.children:
        lk.append({"rel": "child", "href": f"./{child.path}/catalog.json",
                   "type": "application/json", "title": child.title})
    if cfg.single_file(cid):
        assets = single_file_assets(cid, items)
    else:
        for it in tree.items:
            lk.append({"rel": "item", "href": f"./{it['id']}/{it['id']}.json",
                       "type": "application/geo+json", "title": docs.item_label(it)})
        assets = index_asset()
    thumb = TRACKED / cfg.collection_path(cid) / "thumbnail.png"
    if thumb.exists() and thumb.stat().st_size:
        assets["thumbnail"] = {
            "href": "./thumbnail.png", "type": "image/png",
            "title": f"Thumbnail, {c['name']}",
            "description": "The default style over a basemap, framed on the collection extent.",
            "roles": ["thumbnail"],
        }
    return {
        "type": "Collection", "stac_version": cfg.STAC_VERSION,
        "stac_extensions": [cfg.PORTOLAN_SCHEMA, cfg.FILE_EXT, cfg.ATTRIBUTION_EXT] + (
            [e for e in items[0]["stac_extensions"] if e != cfg.FILE_EXT]
            if cfg.single_file(cid) else []),
        "id": cid,
        "title": c["title"],
        "description": docs.collection_description(cid, items),
        "keywords": docs.keywords(cid),
        "license": c["license"],
        "attribution": cfg.attribution(cid),
        "providers": [*c["providers"], cfg.HOST],
        "extent": extent(items),
        "summaries": summaries(items),
        "item_assets": item_assets(items),
        "assets": assets,
        "links": lk,
        "updated": ch["updated"],
        "planet:source_updated": ch["source_updated"],
    }


def group_catalog(gid: str, cids: list[str], built: dict[str, list[dict]],
                  updated: str) -> dict:
    g = cfg.GROUPS[gid]
    rel = f"{gid}/catalog.json"
    lk = [
        {"rel": "root", "href": "../catalog.json", "type": "application/json",
         "title": cfg.CATALOG_TITLE},
        {"rel": "parent", "href": "../catalog.json", "type": "application/json",
         "title": cfg.CATALOG_TITLE},
        {"rel": "self", "href": f"{cfg.PUBLIC_BASE}/{rel}", "type": "application/json"},
        {"rel": "via", "href": cfg.UPSTREAM_BROWSER + g["upstream"], "type": "text/html",
         "title": "This sample in Planet's STAC browser"},
        {"rel": "canonical", "href": cfg.UPSTREAM_STAC + g["upstream"],
         "type": "application/json", "title": "Upstream STAC document (Planet)"},
        *doc_links("Catalog"), *nav_links(rel),
    ]
    if g["license"]:
        t, u = cfg.LICENSES[g["license"]]
        lk.append({"rel": "license", "href": u, "type": "text/html", "title": t})
    for cid in cids:
        lk.append({"rel": "child", "href": f"./{cid}/collection.json",
                   "type": "application/json", "title": cfg.COLLECTIONS[cid]["title"]})
    return {"type": "Catalog", "stac_version": cfg.STAC_VERSION,
            "stac_extensions": [cfg.PORTOLAN_SCHEMA],
            "id": gid, "title": g["title"],
            "description": docs.group_description(gid, cids, built),
            "links": lk, "updated": updated}


def merge_links(existing: list[dict], generated: list[dict]) -> list[dict]:
    owned = {(g["rel"], g.get("type")) for g in generated}
    return [x for x in existing if (x["rel"], x.get("type")) not in owned] + generated


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def source_updated(items: list[dict]) -> str | None:
    """The newest `updated` Planet gives on the collection's items, if any."""
    times = [it["properties"]["updated"] for it in items
             if isinstance(it["properties"].get("updated"), str)]
    return max(times) if times else None


def main() -> int:
    if not (SRC / "catalog.json").exists() or not ASSET_TABLE.exists():
        fail(f"{SRC} or {ASSET_TABLE} is missing; run tools/fetch_upstream.py")
    fetched = FETCHED.read_text().strip() if FETCHED.exists() else \
        datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    state = load(STATE) if STATE.exists() else {"collections": {}}
    st = Stamper()
    upstream, counts = read_upstream()
    built: dict[str, list[dict]] = {}
    corrected: list[str] = []
    for cid, pairs in upstream.items():
        if not pairs:
            fail(f"{cid} has no items")
        built[cid] = [transform_item(cid, k, it, st) for k, it in pairs]
        by_id = {it["id"]: it for it in built[cid]}
        for (gc, target), donor in GEOMETRY_FROM.items():
            if gc == cid and target in by_id and donor in by_id:
                by_id[target]["geometry"] = by_id[donor]["geometry"]
                by_id[target]["bbox"] = by_id[donor]["bbox"]
                corrected.append(f"{cid} {target}: footprint of {donor}")
    total = sum(len(v) for v in built.values())
    if total != counts["upstream item links"]:
        fail(f"built {total} items from {counts['upstream item links']} upstream item links")

    changes = {}
    for cid, items in built.items():
        prev = state.get("collections", {}).get(cid, {})
        digest = items_digest(items)
        same = prev.get("items_digest") == digest
        changes[cid] = {"items_digest": digest, "changed": not same,
                        "updated": prev["updated"] if same else fetched,
                        "source_updated": source_updated(items), "items": len(items)}

    CHANGES.unlink(missing_ok=True)
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(TRACKED, OUT, ignore=shutil.ignore_patterns(".gitkeep"))
    for table in PUBLISHED_TABLES:
        if table.exists():
            (OUT / TABLE_DIR).mkdir(exist_ok=True)
            shutil.copy2(table, OUT / TABLE_DIR / table.name)

    n_subcatalogs = 0
    for cid, items in built.items():
        cdir = OUT / cfg.collection_path(cid)
        cdepth = cfg.collection_path(cid).count("/") + 1
        tree = Node("", "", [] if cfg.single_file(cid) else list(items))
        split(tree, 0)
        for node in walk(tree):
            depth = node.path.count("/") + 1 if node.path else 0
            ndir = cdir / node.path if node.path else cdir
            if depth:
                cat = catalog_doc(cid, node, depth, changes[cid]["updated"])
                write_json(ndir / "catalog.json", cat)
                (ndir / "README.md").write_text(docs.subcatalog_readme(cid, node, cat), encoding="utf-8")
                (ndir / "AGENTS.md").write_text(docs.subcatalog_agents(cid, node), encoding="utf-8")
                n_subcatalogs += 1
            for it in node.items:
                d = depth + cdepth + 1
                it = dict(it)
                it["links"] = [dict(x) for x in it["links"]]
                for x in it["links"]:
                    if x["rel"] == "root":
                        x["href"] = f"{up(d)}catalog.json"
                    elif x["rel"] == "collection":
                        x["href"] = f"{up(depth + 1)}collection.json"
                    elif x["rel"] == "parent":
                        x["href"] = "../catalog.json" if depth else "../collection.json"
                write_json(ndir / it["id"] / f"{it['id']}.json", it)
        coll = build_collection(cid, items, tree, changes[cid])
        write_json(cdir / "collection.json", coll)
        (cdir / "README.md").write_text(docs.collection_readme(cid, coll, items), encoding="utf-8")
        (cdir / "AGENTS.md").write_text(docs.collection_agents(cid, coll, items), encoding="utf-8")

    root_updated = max(c["updated"] for c in changes.values())
    for gid in cfg.GROUPS:
        cids = [c for c in cfg.COLLECTIONS if cfg.COLLECTIONS[c]["group"] == gid]
        gcat = group_catalog(gid, cids, built, max(changes[c]["updated"] for c in cids))
        write_json(OUT / gid / "catalog.json", gcat)
        (OUT / gid / "README.md").write_text(docs.group_readme(gid, gcat, cids, built), encoding="utf-8")
        (OUT / gid / "AGENTS.md").write_text(docs.group_agents(gid, cids, built), encoding="utf-8")

    root = load(TRACKED / "catalog.json")
    gen = []
    for name in cfg.ROOT_ORDER:
        if name in cfg.GROUPS:
            gen.append({"rel": "child", "href": f"./{name}/catalog.json",
                        "type": "application/json", "title": cfg.GROUPS[name]["title"]})
        else:
            gen.append({"rel": "child", "href": f"./{name}/collection.json",
                        "type": "application/json", "title": cfg.COLLECTIONS[name]["title"]})
    root["links"] = [x for x in root["links"] if x["rel"] != "child"]
    root["links"] = merge_links(root["links"], nav_links("catalog.json")) + gen
    root["updated"] = root_updated
    write_json(OUT / "catalog.json", root)
    report_counts = dict(counts, **{
        "items": total,
        "assets dropped (file not found)": len(st.dropped),
        "assets dropped (href names another file)": len(st.mislinked),
        "footprints corrected": len(corrected),
        "label hrefs pointed at the bucket's key": len(st.relinked),
        "assets without checksum": st.no_checksum,
        "GeoTIFFs that fail the COG check and have no copy": len(st.not_cog),
        "COG copies used": st.copies,
        "subcatalogs": n_subcatalogs,
    })
    for name in ("README.md", "AGENTS.md"):
        text = (OUT / name).read_text(encoding="utf-8")
        (OUT / name).write_text(docs.fill_root(name, text, built, report_counts, st),
                                encoding="utf-8")
    write_json(REPORT, {"counts": report_counts, "dropped": st.dropped,
                        "mislinked": st.mislinked, "corrected": corrected,
                        "not_cog": st.not_cog,
                        "items_per_collection": {c: len(v) for c, v in built.items()}})
    write_json(CHANGES, changes)
    # The scene behind each single-file collection, which has no item JSON
    # in the catalog; tools/overviews.py draws from it.
    write_json(SINGLE_FILE_ITEMS, {c: built[c] for c in built if cfg.single_file(c)})
    print(json.dumps(report_counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
