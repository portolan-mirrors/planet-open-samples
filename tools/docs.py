"""Generated README.md and AGENTS.md text, for tools/build.py.

Every number here is computed from the items at build time, and each table
of numbers comes with a claim check: an HTML comment holding a DuckDB query
that tests/test_queries.py runs against the published item index, which
returns rows only when the table is wrong. Descriptions of the data are
quoted from Planet's STAC (the upstream collection or catalog description),
with the document linked.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin
from collections import Counter
from pathlib import Path

import site_config as cfg

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "sources" / "upstream"
PLACEHOLDERS = ("@COLLECTIONS@", "@EXCLUDED@", "@DROPPED@", "@ITEM_INDEXES@",
                "@COUNTS@", "@COUNT_CLAIM@")

# Titles for upstream asset keys that carry none. The meanings are Planet's
# product names from its asset keys (`visual:ortho_visual` is the SkySat
# ortho visual product, `analytic_sr_udm2:ortho_analytic_sr` its surface
# reflectance, and so on).
ASSET_TITLES = {
    "visual:ortho_visual": "SkySat Ortho Visual (RGB, 8-bit)",
    "analytic_sr_udm2:ortho_analytic_sr": "SkySat Ortho Analytic Surface Reflectance",
    "analytic_sr_udm2:ortho_analytic_udm2": "SkySat Usable Data Mask 2 (UDM2)",
    "analytic:ortho_analytic": "SkySat Ortho Analytic (radiance)",
    "analytic:ortho_analytic_udm": "SkySat Unusable Data Mask (UDM)",
    "metadata": "Planet metadata (JSON)",
    "thumbnail": "Thumbnail",
    "3B_AnalyticMS_8b_metadata_xml": "PlanetScope analytic metadata (XML)",
    "3B_AnalyticMS_SR_8b_tif": "PlanetScope 8-band surface reflectance",
    "3B_Visual_tif": "PlanetScope Visual (RGB, 8-bit)",
    "3B_udm2_tif": "PlanetScope Usable Data Mask 2 (UDM2)",
    "metadata_json": "Planet metadata (JSON)",
    "3B_AnalyticMS_SR_file_format_tif": "PlanetScope 4-band surface reflectance",
    "3B_AnalyticMS_metadata_xml": "PlanetScope analytic metadata (XML)",
    "analytic_SR_clip_file_format_tif": "SkySat surface reflectance, clipped",
    "analytic_udm_clip_tif": "SkySat Unusable Data Mask (UDM), clipped",
    "udm2_clip_tif": "SkySat Usable Data Mask 2 (UDM2), clipped",
    "mosaic": "Monthly mosaic",
    "labels": "Building footprints",
}

# One sentence per asset key: what the file is. Written from Planet's asset
# titles, band names and collection descriptions in its STAC, checked
# against the band count, data type and band names of one file per asset
# key, read once by hand with rasterio when this mirror was set up.
ASSET_DESCRIPTIONS = {
    "visual:ortho_visual": "Orthorectified, colour-corrected RGB image for viewing, not for analysis.",
    "visual": "Orthorectified, colour-corrected RGB image for viewing (Planet: \"Visual Image with Color Correction\").",
    "analytic_sr_udm2:ortho_analytic_sr": "Orthorectified 4-band surface reflectance.",
    "analytic_sr_udm2:ortho_analytic_udm2": "Usable Data Mask 2: per-pixel clear, snow, shadow, haze, cloud and confidence bands.",
    "analytic:ortho_analytic": "Orthorectified 4-band analytic image (radiance, not reflectance).",
    "analytic:ortho_analytic_udm": "Unusable Data Mask, one band.",
    "all-frames": "ZIP archive of the Basic L1A All-Frames product: the raw frames for 3D reconstruction. Several GB.",
    "metadata": "Planet's metadata record for the scene, JSON.",
    "xml-metadata": "Planet's metadata record for the scene, XML.",
    "metadata_json": "Planet's metadata record for the scene, JSON.",
    "thumbnail": "Small PNG preview from Planet.",
    "copc": "Coloured 3D point cloud made from the stereo frames by Geofox.ai, as a Cloud-Optimized Point Cloud (COPC).",
    "dsm": "Digital surface model from the stereo frames by Geofox.ai: one float32 band of height.",
    "ortho-rgb": "True orthophoto from the stereo frames by Geofox.ai, RGB with alpha.",
    "3B_AnalyticMS_8b_metadata_xml": "Planet's analytic metadata for the scene, XML.",
    "3B_AnalyticMS_metadata_xml": "Planet's analytic metadata for the scene, XML.",
    "3B_AnalyticMS_SR_8b_tif": "PlanetScope 8-band surface reflectance (coastal blue to near infrared).",
    "3B_AnalyticMS_SR_file_format_tif": "PlanetScope 4-band surface reflectance (blue, green, red, near infrared).",
    "3B_Visual_tif": "PlanetScope RGB image for viewing, with alpha.",
    "3B_udm2_tif": "Usable Data Mask 2: per-pixel clear, snow, shadow, haze, cloud and confidence bands.",
    "analytic_SR_clip_file_format_tif": "SkySat 4-band surface reflectance, clipped to the exercise area.",
    "analytic_udm_clip_tif": "SkySat Unusable Data Mask, clipped to the exercise area.",
    "udm2_clip_tif": "SkySat Usable Data Mask 2, clipped to the exercise area.",
    "sr": "Surface reflectance, one band per spectral band.",
    "qa": "Quality assurance layers for the surface reflectance.",
    "udm": "Usable Data Mask: per-pixel clear, snow, shadow, haze, cloud and confidence bands.",
    "radiance": "Tanager top-of-atmosphere radiance cube, HDF5 (about 424 bands, 400 to 2500 nm, per Planet's collection description).",
    "cb": "Crop Biomass Proxy, one band.",
    "lst": "Land Surface Temperature.",
    "swc": "Soil Water Content.",
    "qf": "Quality flag for the product in the same item.",
    "acd": "Aboveground Carbon Density.",
    "acd-doy": "Aboveground Carbon Density: day of year of the observation.",
    "acd-qa": "Aboveground Carbon Density: quality flag.",
    "acd-uc": "Aboveground Carbon Density: uncertainty.",
    "acd-mmu": "Aboveground Carbon Density using a minimum mapping unit.",
    "acd-mmu-uc": "Aboveground Carbon Density using a minimum mapping unit: uncertainty.",
    "cc": "Canopy Cover.", "cc-change": "Canopy Cover change.",
    "cc-doy": "Canopy Cover: day of year of the observation.", "cc-qa": "Canopy Cover: quality flag.",
    "cc-uc": "Canopy Cover: uncertainty.",
    "ch": "Canopy Height.", "ch-change": "Canopy Height change.",
    "ch-doy": "Canopy Height: day of year of the observation.", "ch-qa": "Canopy Height: quality flag.",
    "ch-uc": "Canopy Height: uncertainty.",
    "mosaic": "Planet monthly basemap of one SpaceNet 7 area, RGB with alpha, 1024 by 1024 pixels in Web Mercator.",
    "labels": "Building footprint polygons for one area and month, GeoJSON.",
}


def asset_description(key: str) -> str:
    base = key.removesuffix("-source")
    return ASSET_DESCRIPTIONS.get(base, "A file Planet's STAC lists for the item.")


# What each collection's items are, as a noun, for counts in prose.
ITEM_NOUN = {
    "skysat-cng-scenes": "SkySat collect", "skysat-walvis-bay": "SkySat collect",
    "panama-bloom": "scene", "pembamoto-regreening": "scene",
    "brandenburg-agriculture": "scene", "fusion-nebraska-2021": "daily image",
    "ft-mckay-psscene": "scene", "ft-mckay-skysat": "scene",
    "ft-mckay-arps": "daily image", "ft-mckay-tanager": "scene", "ft-mckay-fc-diligence": "annual product",
    "ft-mckay-fc-monitoring": "quarterly product", "ft-mckay-crop-biomass": "daily image",
    "ft-mckay-swc": "daily image", "ft-mckay-lst": "image",
    "sn7-train-source": "monthly mosaic", "sn7-train-labels": "label file",
    "sn7-test-source": "monthly mosaic",
}


def noun(cid: str) -> str:
    return ITEM_NOUN.get(cid, "item")


def plural(n: int, word: str) -> str:
    if n == 1:
        return f"1 {word}"
    if word.endswith("y") and not word.endswith(("ay", "ey", "oy")):
        return f"{n:,} {word[:-1]}ies"
    if word.endswith(("s", "sh", "ch")):
        return f"{n:,} {word}es"
    return f"{n:,} {word}s"


def table(headers: list[str], rows: list[list]) -> str:
    def cell(v) -> str:
        return str(v).replace("|", "\\|").replace("\n", " ")
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def sql_str(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def items_url(cid: str) -> str:
    return f"{cfg.PUBLIC_BASE}/{cfg.collection_path(cid)}/items.parquet"


def nav_line(rel_json: str) -> str:
    return (f"[Open in data browser]({cfg.browser_url(rel_json)}) · "
            f"[Source repository]({cfg.REPO_URL}) · "
            f"[Report a problem]({cfg.REPO_URL}/issues) · "
            f"[Hosting repository]({cfg.SOURCE_COOP_PAGE})")


def asset_title(key: str, asset: dict) -> str:
    return asset.get("title") or ASSET_TITLES.get(key) or key


def item_time(item: dict) -> str:
    p = item["properties"]
    return p.get("datetime") or p.get("start_datetime")


def item_label(item: dict) -> str:
    p = item["properties"]
    t = item_time(item)
    plat = p.get("platform")
    return f"{item['id']}, {t[:10]}" + (f", {plat}" if plat else "")


def span(items: list[dict]) -> tuple[str, str]:
    times = sorted(item_time(it) for it in items)
    return times[0][:10], times[-1][:10]


def upstream_doc(path: str) -> dict:
    return json.loads((SRC / path).read_text(encoding="utf-8"))


def link_bare_urls(text: str) -> str:
    """Make every bare URL in quoted upstream text a markdown link."""
    return re.sub(r"(?<![(\[<])(https?://[^\s)\]\"']+[^\s)\]\"'.,])",
                  lambda m: f"[{m.group(1)}]({m.group(1)})", text)


def upstream_description(path: str) -> str:
    d = upstream_doc(path).get("description", "").strip()
    return link_bare_urls(d)


def quote(text: str) -> str:
    return "\n".join("> " + line if line else ">" for line in text.splitlines())


def keywords(cid: str) -> list[str]:
    c = cfg.COLLECTIONS[cid]
    base = {"open-skysat": ["SkySat", "stereo", "Cloud Native Geospatial Awards"],
            "planet-university": ["Planet University", "education", "PlanetScope"],
            "open-canada": ["Open Canada", "Fort McKay", "Alberta"],
            "spacenet-7": ["SpaceNet", "building footprints", "machine learning"],
            None: ["Planet Fusion", "surface reflectance", "Nebraska"]}[c["group"]]
    return ["Planet", *base, c["name"], "open data"]


# SQL for the UTC year and the dates the subcatalogs file items under.
def sql_time(items: list[dict]) -> str:
    """The item time in SQL. Only the Open SkySat 3D items have a null
    datetime and an interval, and an index without them has no
    start_datetime column to fall back on."""
    if any(it["properties"].get("datetime") is None for it in items):
        return "coalesce(datetime, start_datetime)"
    return "datetime"


def sql_year(items: list[dict]) -> str:
    return f"strftime({sql_time(items)} AT TIME ZONE 'UTC', '%Y')"


def year_counts(items: list[dict]) -> Counter:
    from build import utc_date
    return Counter(utc_date(item_time(it))[:4] for it in items)


def year_claim(cid: str, items: list[dict]) -> str:
    rows = ", ".join(f"('{y}', {n})" for y, n in sorted(year_counts(items).items()))
    return (f"<!-- claim check: the items per UTC year above\n"
            f"WITH claim(y, n) AS (VALUES {rows}),\n"
            f"data AS (SELECT {sql_year(items)} AS y, count(*) AS n\n"
            f"  FROM read_parquet('{items_url(cid)}') GROUP BY 1)\n"
            f"SELECT * FROM claim FULL JOIN data USING (y)\n"
            f"WHERE claim.n IS DISTINCT FROM data.n\n-->")


def asset_counts(items: list[dict]) -> list[tuple[str, str, str, int]]:
    """(key, title, media type, items with it), in first-seen order."""
    seen: dict[str, list] = {}
    for it in items:
        for k, a in it["assets"].items():
            if k not in seen:
                seen[k] = [k, asset_title(k, a), a.get("type", ""), 0]
            seen[k][3] += 1
            if seen[k][2] != a.get("type", ""):
                seen[k][2] = "mixed"
    return [tuple(v) for v in seen.values()]


def sql_ident(key: str) -> str:
    return '"' + key.replace('"', '""') + '"'


def asset_claim(cid: str, counts) -> str:
    def has(k: str) -> str:
        return f"json_extract_string(to_json(assets), {sql_str('$.' + json.dumps(k) + '.href')}) IS NOT NULL"
    conds = " OR ".join(f"count(*) FILTER (WHERE {has(k)}) <> {n}" for k, _t, _m, n in counts)
    return (f"<!-- claim check: the asset counts above\n"
            f"SELECT count(*) FROM read_parquet('{items_url(cid)}')\n"
            f"HAVING {conds}\n-->")


def short_type(media: str) -> str:
    return {cfg.COG_TYPE: "COG", cfg.GEOTIFF_TYPE: "GeoTIFF",
            "application/json": "JSON", "image/png": "PNG", "image/jpeg": "JPEG",
            "application/xml": "XML", "text/xml": "XML", "application/zip": "ZIP",
            "application/geo+json": "GeoJSON", "application/x-hdf5": "HDF5", "application/vnd.laszip+copc": "COPC",
            "image/tiff": "TIFF"}.get(media, media or "not stated")


def crs_counts(items: list[dict]) -> Counter:
    out = Counter()
    for it in items:
        p = it["properties"]
        code = p.get("proj:code")
        if code is None:
            for a in it["assets"].values():
                code = a.get("proj:code")
                if code:
                    break
        out[code or "not stated in the STAC"] += 1
    return out


def data_key(items: list[dict]) -> str | None:
    """The asset key that most items carry with the `data` role: the one the
    collection's overview draws if every item has it, else imagery first."""
    cid = items[0].get("collection") if items else None
    drawn = cfg.COLLECTIONS.get(cid, {}).get("overview")
    if drawn and all(drawn in it["assets"] for it in items):
        return drawn
    if (cog := cog_key(items)):
        return cog
    counts = Counter()
    for it in items:
        for k, a in it["assets"].items():
            if "data" in a.get("roles", []) and not k.endswith("-source"):
                counts[k] += 1
    if not counts:
        return None
    best = max(counts.values())
    prefer = [k for k, n in counts.items() if n == best]
    for want in ("visual", "mosaic", "sr", "ortho-rgb"):
        for k in prefer:
            if want in k:
                return k
    return sorted(prefer)[0]


def license_line(cid: str) -> str:
    c = cfg.COLLECTIONS[cid]
    title, url = cfg.LICENSES[c["license"]]
    if c["group"] == "open-canada":
        attr = f"Attribution, as Planet asks: {link_bare_urls(cfg.OPEN_CANADA_ATTRIBUTION)}."
    elif c["group"] == "spacenet-7":
        attr = (f"{cfg.SN7_ATTRIBUTION}. The imagery is Planet's; credit SpaceNet and "
                "Planet Labs PBC.")
    else:
        attr = ("Planet's STAC names the licence but gives no attribution wording "
                "for this sample; credit Planet Labs PBC.")
    return f"[{title}]({url}) (`{c['license']}`), from Planet's STAC. {attr}"


# --------------------------------------------------------------------------
# Collections
# --------------------------------------------------------------------------

def collection_description(cid: str, items: list[dict]) -> str:
    c = cfg.COLLECTIONS[cid]
    first, last = span(items)
    host = "the SpaceNet bucket on AWS" if c["group"] == "spacenet-7" else "Planet's bucket"
    return (f"{plural(len(items), noun(cid)).capitalize()} from Planet's open STAC, "
            f"{first} to {last}, under {c['license']}. The files stay in {host} "
            f"and are linked in place. The [README](README.md) describes the data; "
            f"the [agent guide](AGENTS.md) has the recipes.")


LIMITS = {
    "skysat-cng-scenes": ["The four scenes are at four different places; Planet's "
                          "STAC does not name the places."],
    "skysat-cocabamba": ["The stereo capture `20201230_151906_ssc13_u0001` lists a "
                         "surface reflectance file that does not exist, and has no "
                         "visual asset; only its L1A frames and metadata remain."],
    "skysat-walvis-bay": ["Planet's note: \"These items don't yet have analytic "
                          "assets, just visual ones.\""],
    "panama-bloom": ["The analytic metadata XML of `20220310_154305_84_2402` does "
                     "not exist upstream, so that item has no XML asset."],
    "sn7-train-source": ["The training split: each image item has a label item in "
                         "`sn7-train-labels` for the same area and month."],
    "sn7-test-source": ["The test split: Planet's STAC lists no labels for it, so "
                        "this mirror has none."],
    "sn7-train-labels": ["Planet's STAC names each label file "
                         "`<image>.tif_Buildings.geojson`, a key the bucket lacks. "
                         "The mirror links `<image>_Buildings.geojson`, which the "
                         "bucket listing holds; the label GeoJSON keeps Planet's "
                         "pixel-free geographic coordinates."],
    "ft-mckay-tanager": ["The radiance files are HDF5, not a cloud-native format: "
                         "a reader downloads the whole file (about 720 MB) to read "
                         "any of it. They keep the `source` role. Planet's Tanager "
                         "Core Imagery, mirrored separately as "
                         "[planet-tanager-core-imagery](https://source.coop/portolan-mirrors/planet-tanager-core-imagery), "
                         "has Zarr conversions of other Tanager scenes."],
    "ft-mckay-lst": ["The products are twice daily, at 01:30 and 13:30 UTC; the "
                     "item time is the overpass time Planet gives."],
}


def overview_line(cid: str) -> str:
    """What the collection's overview shows, from its settings in
    tools/site_config.py, which tools/overviews.py draws from."""
    c = cfg.COLLECTIONS[cid]
    if not c.get("overview"):
        return ""
    if c.get("colormap"):
        how = (f"band 1 of `{c['overview']}`, scale applied, through the "
               f"{c['colormap']} ramp from its 2nd to its 98th percentile")
    elif c.get("stretch"):
        how = (f"bands {', '.join(map(str, c['bands']))} of `{c['overview']}` as red, "
               f"green and blue, stretched from {c['stretch'][0]} to {c['stretch'][1]}")
    else:
        how = f"the RGB bands of `{c['overview']}`"
    return ("The collection's `overview` asset (`overview.tif`, 8-bit RGBA in Web "
            f"Mercator) is a preview, not data: {how}, from the newest file at each "
            "place. Its description gives the pixel size and the exact range. "
            "Analyse the item files.")


def single_file_readme(cid: str, coll: dict, items: list[dict]) -> str:
    c = cfg.COLLECTIONS[cid]
    rel = f"{cfg.collection_path(cid)}/collection.json"
    key, a = next((k, v) for k, v in coll["assets"].items() if "data" in v.get("roles", []))
    it = items[0]
    up_url = cfg.UPSTREAM_STAC + c["upstream"]
    return "\n".join([
        f"# {coll['title']}", "", nav_line(rel), "",
        f"One Analysis-Ready PlanetScope image, `{it['id']}`, dated {item_time(it)} (UTC), as one "
        f"file: the collection's `{key}` asset. Planet describes the "
        f"[upstream collection]({up_url}) so:", "",
        quote(upstream_description(c["upstream"])), "",
        "With one file there is nothing to index, so this is a single-file "
        "collection: the COG is a collection asset and there are no items. "
        "The [agent guide](AGENTS.md) reads it.", "",
        "## The file", "",
        table(["Asset key", "Title", "Format", "Size"],
              [[f"`{key}`", a["title"], short_type(a["type"]),
                f"{a['file:size'] / 1e6:,.0f} MB"]]), "",
        f"It links in place: <{a['href']}>.", "",
        overview_line(cid), "",
        "## License", "", license_line(cid), "",
        "## Limitations", "",
        "- A sample, not a coverage: Planet picked this date and place.", ""])


def single_file_agents(cid: str, coll: dict) -> str:
    key, a = next((k, v) for k, v in coll["assets"].items() if "data" in v.get("roles", []))
    return "\n".join([
        f"# Agent guide: {coll['title']}", "",
        f"Hosts and quirks shared by every collection: "
        f"[catalog agent guide]({cfg.source_url('AGENTS.md')}).", "",
        f"This collection is one file, the `{key}` asset of the collection, with "
        f"no items and no item index. It is in {a.get('proj:code', 'the CRS stored in the file')}; "
        "read the CRS from the file before you overlay pixels.", "",
        "Read a small overview with rasterio (range requests, not the whole file):", "",
        "```python",
        "import json, urllib.request, rasterio",
        f"url = {json.dumps(cfg.PUBLIC_BASE + '/' + cfg.collection_path(cid) + '/collection.json')}",
        f"href = json.load(urllib.request.urlopen(url))[\"assets\"][{json.dumps(key)}][\"href\"]",
        "with rasterio.open(href) as src:",
        "    level = src.overviews(1)[-1] if src.overviews(1) else 1",
        "    data = src.read(1, out_shape=(src.height // level, src.width // level))",
        "    print(src.crs, src.count, data.shape)", "```", ""] + related(cid))


def collection_readme(cid: str, coll: dict, items: list[dict]) -> str:
    if cfg.single_file(cid):
        return single_file_readme(cid, coll, items)
    c = cfg.COLLECTIONS[cid]
    rel = f"{cfg.collection_path(cid)}/collection.json"
    first, last = span(items)
    counts = asset_counts(items)
    years = year_counts(items)
    up_url = cfg.UPSTREAM_STAC + c["upstream"]
    lines = [f"# {coll['title']}", "", nav_line(rel), "",
             f"{plural(len(items), noun(cid)).capitalize()}, {first} to {last} (UTC), "
             f"from Planet's open STAC. Planet describes the "
             f"[upstream collection]({up_url}) so:", "",
             quote(upstream_description(c["upstream"])), ""]
    if c["upstream"] != (g := cfg.GROUPS.get(c["group"] or "", {}).get("upstream")) and g:
        lines += [f"The [{cfg.GROUPS[c['group']]['title']}]({cfg.UPSTREAM_STAC + g}) "
                  "sample it belongs to: see the "
                  f"[group README]({cfg.source_url(c['group'] + '/README.md')}).", ""]
    lines += ["The files stay where Planet's STAC points; this mirror links them in "
              "place and adds their size and MD5 checksum. The [agent guide](AGENTS.md) "
              "has the queries.", "",
              *([overview_line(cid), ""] if overview_line(cid) else []),
              "## Assets", "",
              table(["Asset key", "Title", "Format", "Items"],
                    [[f"`{k}`", t, short_type(m), n] for k, t, m, n in counts]), "",
              asset_claim(cid, counts), "",
              "## Items per year", "",
              " · ".join(f"{y}: {n}" for y, n in sorted(years.items())) + " (UTC).", "",
              year_claim(cid, items), "",
              "## Quickstart", ""]
    key = data_key(items)
    sel = f", assets.{sql_ident(key)}.href AS {sql_ident(re.sub(r'[^a-z0-9_]', '_', key.lower()))}" if key else ""
    lines += ["List the items, newest first (DuckDB):", "", "```sql",
              f"SELECT id, {sql_time(items)} AS acquired{sel}",
              f"FROM read_parquet('{items_url(cid)}')",
              "ORDER BY acquired DESC;", "```", "",
              "## License", "", license_line(cid), "",
              "## Limitations", ""]
    lim = list(LIMITS.get(cid, []))
    not_cog = [k for k, _t, m, _n in counts if m == cfg.GEOTIFF_TYPE]
    if not_cog:
        lim.append("Some GeoTIFFs here fail a COG validation upstream and have no "
                   "COG copy yet: " + ", ".join(f"`{k}`" for k in not_cog) + ".")
    if any(k.endswith("-source") for k, *_ in counts):
        lim.append("Planet's GeoTIFF is not cloud-optimized, so the mirror serves a "
                   "COG copy as the data asset and keeps Planet's file as the "
                   "`-source` asset beside it. Pixels are unchanged.")
    lim.append("A sample, not a coverage: Planet picked these dates and places.")
    lines += [f"- {x}" for x in lim] + [""]
    return "\n".join(lines)


def rasterio_recipe(cid: str, key: str) -> list[str]:
    """Read a small overview of one COG of a collection, range requests only."""
    return ["```python",
            "import duckdb, rasterio",
            "href = duckdb.sql(\"\"\"",
            f"  SELECT assets.{sql_ident(key)}.href FROM read_parquet('{items_url(cid)}')",
            f"  WHERE assets.{sql_ident(key)}.href IS NOT NULL",
            "  ORDER BY id LIMIT 1\"\"\").fetchall()[0][0]",
            "with rasterio.open(href) as src:",
            "    level = src.overviews(1)[-1] if src.overviews(1) else 1",
            "    data = src.read(1, out_shape=(src.height // level, src.width // level))",
            "    print(src.crs, src.count, data.shape)", "```"]


def point_recipe(cid: str, items: list[dict]) -> list[str]:
    """Items whose footprint contains a point inside the first item's."""
    from shapely.geometry import shape
    first = min(items, key=lambda it: it["id"])
    pt = shape(first["geometry"]).representative_point()
    return ["```sql", "INSTALL spatial; LOAD spatial;",
            "SELECT id, " + sql_time(items) + " AS acquired",
            f"FROM read_parquet('{items_url(cid)}')",
            f"WHERE ST_Contains(geometry, ST_Point({pt.x:.4f}, {pt.y:.4f}))",
            "ORDER BY acquired;", "```"]


def cog_key(items: list[dict]) -> str | None:
    """The COG asset key with the `data` role: the one the overview draws if
    every item has it, else the one most items carry (not a `-source`
    file), imagery first; None when the collection has no COG."""
    counts = Counter(k for it in items for k, a in it["assets"].items()
                     if "data" in a.get("roles", []) and a.get("type") == cfg.COG_TYPE
                     and not k.endswith("-source"))
    if not counts:
        return None
    # The asset the collection's overview draws, when every item has it.
    cid = items[0].get("collection")
    drawn = cfg.COLLECTIONS.get(cid, {}).get("overview")
    if drawn and counts.get(drawn) == len(items):
        return drawn
    best = max(counts.values())
    prefer = sorted(k for k, n in counts.items() if n == best)
    for want in ("visual", "mosaic", "sr", "ortho-rgb"):
        for k in prefer:
            if want in k:
                return k
    return prefer[0]


SKIP_PROPS = {"datetime", "start_datetime", "end_datetime", "license", "created",
              "updated", "published", "providers", "title", "description"}


def property_rows(items: list[dict]) -> list[list]:
    """Each scalar item property, with its range or its values, for filters."""
    rows = []
    keys = dict.fromkeys(k for it in items for k in it["properties"])
    for k in keys:
        if k in SKIP_PROPS or k.startswith(("proj:", "pc:")):
            continue
        vals = [v for it in items if (v := it["properties"].get(k)) is not None]
        if not vals or any(isinstance(v, (dict, list)) for v in vals):
            continue
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            lo, hi = min(vals), max(vals)
            shown = f"{lo:g}" if lo == hi else f"{lo:g} to {hi:g}"
        else:
            distinct = sorted({str(v) for v in vals})
            shown = ", ".join(f"`{v}`" for v in distinct[:4]) + (
                f" and {len(distinct) - 4} more" if len(distinct) > 4 else "")
        rows.append([f"`{k}`", shown, len(vals)])
    return rows


def property_claim(cid: str, items: list[dict], rows: list[list]) -> str:
    """Claim check: each listed column's non-null count, and the range of
    the numeric ones, match the index."""
    conds = []
    for row in rows:
        k = row[0].strip("`")
        col = sql_ident(k)
        conds.append(f"count({col}) <> {row[2]}")
        vals = [v for it in items if (v := it["properties"].get(k)) is not None]
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            conds.append(f"min({col}) <> {min(vals)!r} OR max({col}) <> {max(vals)!r}")
    return (f"<!-- claim check: the property table above\n"
            f"SELECT count(*) FROM read_parquet('{items_url(cid)}')\n"
            f"HAVING {' OR '.join(conds)}\n-->")


def collection_agents(cid: str, coll: dict, items: list[dict]) -> str:
    """Only what differs by collection: the files, the CRS, the quirks and
    one recipe. The recipes every collection shares are in the group's
    agent guide, so these do not repeat across siblings."""
    if cfg.single_file(cid):
        return single_file_agents(cid, coll)
    c = cfg.COLLECTIONS[cid]
    url = items_url(cid)
    crs = crs_counts(items)
    key = data_key(items)
    counts = asset_counts(items)
    cog = cog_key(items)
    guide = (f"[{cfg.GROUPS[c['group']]['title']} agent guide]"
             f"({cfg.source_url(c['group'] + '/AGENTS.md')})" if c["group"] else None)
    head = (f"Shared recipes: {guide}. " if guide else "")
    props = property_rows(items)
    lines = [f"# Agent guide: {coll['title']}", "",
             f"{head}Columns and hosts: [catalog agent guide]({cfg.source_url('AGENTS.md')}).", "",
             "## Files in each item", "",
             table(["Asset key", "What it is", "Items"],
                   [[f"`{k}`", asset_description(k), n] for k, _t, _m, n in counts]), ""]
    if props:
        lines += ["## Item properties to filter on", "",
                  "Columns of `items.parquet`, from Planet's STAC:", "",
                  table(["Column", "Values", "Items"], props), "",
                  property_claim(cid, items, props), ""]
    lines += ["## Coordinate reference systems", ""]
    stated = {k: n for k, n in crs.items() if k != "not stated in the STAC"}
    if stated:
        lines += ["The item geometry and bbox are WGS 84. The rasters are in "
                  + ", ".join(f"{k} ({plural(n, 'item')})" for k, n in sorted(stated.items()))
                  + ", from `proj:code`"
                  + ("; reproject before you overlay pixels from two zones." if len(stated) > 1 else "."), ""]
    missing = crs.get("not stated in the STAC", 0)
    if missing:
        bare = [it for it in items if "not stated in the STAC" in crs_counts([it])]
        bare_cog = cog_key(bare)
        types = {a.get("type") for it in bare for a in it["assets"].values()
                 if "data" in a.get("roles", [])}
        if bare_cog and guide:
            how = (f"the `{bare_cog}` COG holds it; the {guide}'s rasterio recipe, with "
                   "this collection's URL and key, prints it.")
        elif bare_cog:
            how = "each COG holds its CRS; the rasterio recipe below prints it."
        elif types <= {"application/geo+json"}:
            how = "the data are GeoJSON, in longitude and latitude (WGS 84)."
        elif "application/x-hdf5" in types:
            how = ("the HDF5 file holds its georeferencing; reading it means "
                   "downloading the whole file.")
        else:
            how = "the file holds its CRS."
        lines += [f"No `proj:code` for {plural(missing, 'item')} in Planet's STAC; {how}", ""]
    epsg = sorted(k for k in crs if k.startswith("EPSG:"))
    if epsg and any("proj:code" in it["properties"] for it in items):
        lines += ["<!-- claim check: the CRS codes above appear in the index\n"
                  "SELECT c FROM (VALUES " + ", ".join(f"({sql_str(k)})" for k in epsg) + ") v(c)\n"
                  f"WHERE c NOT IN (SELECT DISTINCT \"proj:code\" FROM read_parquet('{url}'))\n-->", ""]
    if LIMITS.get(cid):
        lines += ["## Quirks", ""] + [f"- {x}" for x in LIMITS[cid]] + [""]
    if cid == "sn7-train-source":
        lines += ["<!-- claim check: every training image item has its label item\n"
                  f"SELECT s.id FROM read_parquet('{url}') s\n"
                  f"ANTI JOIN read_parquet('{items_url('sn7-train-labels')}') l\n"
                  "  ON replace(l.id, 'sn7_train_labels_', '') = replace(s.id, 'sn7_train_source_', '')\n-->", ""]
    if key:
        lines += ["## Recipe", "",
                  (f"Every `{key}` file, oldest first:"
                   if all(key in it["assets"] for it in items) else
                   f"Every `{key}` file (not all items have one), oldest first:"), "", "```sql",
                  f"SELECT id, {sql_time(items)} AS acquired, assets.{sql_ident(key)}.href AS href,",
                  f"       assets.{sql_ident(key)}.\"file:size\" AS bytes",
                  f"FROM read_parquet('{url}')",
                  *([] if all(key in it["assets"] for it in items)
                    else [f"WHERE assets.{sql_ident(key)}.href IS NOT NULL"]),
                  "ORDER BY acquired;", "```", ""]
    if not guide:
        # No group guide holds the shared recipes for this collection.
        lines += ["Items whose footprint contains a point (here a point inside "
                  "the first item's footprint):", ""] + point_recipe(cid, items) + [""]
        if cog:
            lines += ["Read a small overview of one file with rasterio (range "
                      "requests, not the whole file):", ""] + rasterio_recipe(cid, cog) + [""]
    lines += related(cid)
    return "\n".join(lines)


def related(cid: str) -> list[str]:
    g = cfg.COLLECTIONS[cid]["group"]
    sibs = [c for c in cfg.COLLECTIONS if cfg.COLLECTIONS[c]["group"] == g and c != cid]
    out = ["## Related collections", ""]
    if g == "spacenet-7":
        out += ["The training labels join the training imagery on the area and month: "
                "a label item's `source` link names its image item. In SQL, the id "
                "suffix after `sn7_train_labels_` equals the one after "
                "`sn7_train_source_`:", "", "```sql",
                "SELECT l.id AS labels, s.id AS image, s.assets.mosaic.href AS mosaic,",
                "       l.assets.labels.href AS footprints",
                f"FROM read_parquet('{items_url('sn7-train-labels')}') l",
                f"JOIN read_parquet('{items_url('sn7-train-source')}') s",
                "  ON replace(l.id, 'sn7_train_labels_', '') = replace(s.id, 'sn7_train_source_', '')",
                "LIMIT 5;", "```", "",
                "<!-- claim check: every label item has its image item\n"
                f"SELECT l.id FROM read_parquet('{items_url('sn7-train-labels')}') l\n"
                f"ANTI JOIN read_parquet('{items_url('sn7-train-source')}') s\n"
                "  ON replace(l.id, 'sn7_train_labels_', '') = replace(s.id, 'sn7_train_source_', '')\n-->", ""]
    if sibs:
        out += [f"The {plural(len(sibs), 'other collection')} of this sample: "
                f"[{cfg.GROUPS[g]['title']}]({cfg.source_url(g + '/README.md')}).", ""]
    else:
        out += [f"The other samples: [catalog README]({cfg.source_url('README.md')}).", ""]
    return out


# --------------------------------------------------------------------------
# Groups
# --------------------------------------------------------------------------

GROUP_INTRO = {
    "open-skysat": ("SkySat collects that Planet tasked for the winners of the "
                    f"[Cloud Native Geospatial Awards]({cfg.CNG_AWARDS}): four "
                    "single scenes, four stereo sites with 3D products made by "
                    "[Geofox.ai](https://geofox.ai/), and a rapid-revisit day over "
                    "Walvis Bay. One collection per site."),
    "planet-university": (f"Scenes for [Planet University]({cfg.PLANET_UNIVERSITY}) "
                          "lab exercises, one collection per exercise. The licence "
                          "differs by exercise; each collection states its own."),
    "open-canada": (f"Planet's [Open Canada]({cfg.OPEN_CANADA_PAGE}) sample over "
                    "Fort McKay, Alberta: "
                    + plural(sum(1 for c in cfg.COLLECTIONS.values() if c["group"] == "open-canada"),
                             "product")
                    + " over one area, from PlanetScope, SkySat and Tanager scenes "
                    "to soil water, land surface "
                    "temperature, crop biomass and forest carbon. One collection "
                    "per product."),
    "spacenet-7": (f"The [SpaceNet 7]({cfg.SN7_PAGE}) Multi-Temporal Urban "
                   "Development Challenge data: Planet monthly basemaps of about "
                   "100 areas and building footprint labels for the training "
                   f"areas. The files are in SpaceNet's public bucket on the "
                   f"[Registry of Open Data on AWS]({cfg.SN7_REGISTRY})."),
}


def group_description(gid: str, cids: list[str], built: dict[str, list[dict]]) -> str:
    n = sum(len(built[c]) for c in cfg.indexed(cids))
    return (f"{plural(len(cids), 'collection')}, {plural(n, 'item')} in all, mirrored "
            "from Planet's open STAC. Start at the [README](README.md).")


def group_readme(gid: str, cat: dict, cids: list[str], built: dict[str, list[dict]]) -> str:
    g = cfg.GROUPS[gid]
    rows = []
    for c in cids:
        first, last = span(built[c])
        n = "1 file, no items" if cfg.single_file(c) else len(built[c])
        rows.append([f"[{cfg.COLLECTIONS[c]['title']}]({cfg.browser_url(cfg.collection_path(c) + '/collection.json')})",
                     f"`{cfg.COLLECTIONS[c]['license']}`", n, f"{first} to {last}",
                     f"[README]({cfg.source_url(cfg.collection_path(c) + '/README.md')})"])
    ix = cfg.indexed(cids)
    claim = ("<!-- claim check: the item counts in the table above\n"
             "WITH claim(c, n) AS (VALUES " + ", ".join(f"({sql_str(c)}, {len(built[c])})" for c in ix) + "),\n"
             "data AS (SELECT collection AS c, count(*) AS n FROM read_parquet([\n  "
             + ",\n  ".join(sql_str(items_url(c)) for c in ix) + "\n], union_by_name = true) GROUP BY 1)\n"
             "SELECT * FROM claim FULL JOIN data USING (c) WHERE claim.n IS DISTINCT FROM data.n\n-->")
    lic = ""
    if g["license"]:
        t, u = cfg.LICENSES[g["license"]]
        lic = f"Every collection here is [{t}]({u}) (`{g['license']}`)."
    return "\n".join([
        f"# {cat['title']}", "", nav_line(f"{gid}/catalog.json"), "",
        GROUP_INTRO[gid], "",
        "Planet's description of the sample "
        f"([upstream]({cfg.UPSTREAM_STAC + g['upstream']})):", "",
        quote(upstream_description(g["upstream"])), "",
        table(["Collection", "Licence", "Items", "Acquired (UTC)", "Docs"], rows), "",
        claim, "",
        "The [agent guide](AGENTS.md) reads the collections together.", "",
        "## License", "", lic or "Each collection states its own licence.", "",
        "## Provenance", "",
        f"Planet's STAC [`{g['upstream']}`]({cfg.UPSTREAM_STAC + g['upstream']}). The item JSON "
        "is rebuilt from Planet's; the files are linked, not copied. The changes are "
        f"listed in the [catalog README]({cfg.source_url('README.md')}).", ""])


def group_agents(gid: str, cids: list[str], built: dict[str, list[dict]]) -> str:
    idx = cfg.indexed(cids)
    t = sql_time([it for c in idx for it in built[c]])
    urls = ",\n  ".join(sql_str(items_url(c)) for c in idx)
    lines = [
        f"# Agent guide: {cfg.GROUPS[gid]['title']}", "",
        f"Columns and quirks: [catalog agent guide]({cfg.source_url('AGENTS.md')}). "
        "Each collection's own guide lists its files, CRS and quirks. The "
        "collections of this group, read together:", "",
        "```sql",
        "SELECT collection, count(*) AS items,",
        f"       min({t}) AS first, max({t}) AS last",
        f"FROM read_parquet([\n  {urls}\n], union_by_name = true)",
        "GROUP BY collection ORDER BY items DESC;", "```", ""]
    first = idx[0]
    lines += [f"Items whose footprint contains a point. The point is inside the first "
              f"item of `{first}`; for another collection, change both the URL and the "
              "point:", ""]
    lines += point_recipe(first, built[first]) + [""]
    cog = next(((c, k) for c in idx if (k := cog_key(built[c]))), None)
    if cog:
        lines += [f"Read a small overview of one file with rasterio, here the `{cog[1]}` "
                  f"file of `{cog[0]}` (range requests, not the whole file; it prints "
                  "the CRS the STAC may not state). For another collection, change the "
                  "URL and the asset key:", ""]
        lines += rasterio_recipe(*cog) + [""]
    if any(cfg.single_file(c) for c in cids):
        lines += [f"{', '.join(f'`{c}`' for c in cids if cfg.single_file(c))} is a single-file "
                  "collection: one COG as a collection asset, no items and no index.", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Subcatalogs: browsing aids, kept short
# --------------------------------------------------------------------------

def subcatalog_description(cid: str, node) -> str:
    from build import walk
    n = sum(len(x.items) for x in walk(node))
    return (f"{plural(n, 'item')} of the {cfg.COLLECTIONS[cid]['name']} collection, "
            f"{node.title} (UTC). See the [README](README.md).")


def subcatalog_readme(cid: str, node, cat: dict) -> str:
    from build import walk
    base = f"{cfg.collection_path(cid)}/{node.path}"
    rows = [[f"[{c.title}]({cfg.browser_url(base + '/' + c.path.rsplit('/', 1)[-1] + '/catalog.json')})",
             sum(len(x.items) for x in walk(c))] for c in node.children]
    rows += [[f"`{it['id']}`", item_time(it)[:19]] for it in node.items]
    return "\n".join([
        f"# {cat['title']}", "", nav_line(base + "/catalog.json"), "",
        cat["description"].replace(" See the [README](README.md).", ""), "",
        table(["Part or item", "Items or time (UTC)"], rows), "",
        f"Licence, provenance and caveats: [collection README]"
        f"({cfg.source_url(cfg.collection_path(cid) + '/README.md')}).", ""])


def subcatalog_agents(cid: str, node) -> str:
    return "\n".join([
        f"# Agent guide: {cid}, {node.title}", "",
        "This subcatalog only groups item JSON for browsing. Query the "
        f"collection's item index instead ([agent guide]"
        f"({cfg.source_url(cfg.collection_path(cid) + '/AGENTS.md')})).", ""])


# --------------------------------------------------------------------------
# Root documents: hand-written in catalog/, with generated parts
# --------------------------------------------------------------------------

def fill_root(name: str, text: str, built: dict[str, list[dict]], counts: dict, st) -> str:
    rows = []
    for cid, items in built.items():
        c = cfg.COLLECTIONS[cid]
        first, last = span(items)
        n = "1 file, no items" if cfg.single_file(cid) else len(items)
        rows.append([f"[{c['title']}]({cfg.browser_url(cfg.collection_path(cid) + '/collection.json')})",
                     f"`{cid}`", f"`{c['license']}`", n, f"{first} to {last}"])
    excl = [[f"[{t}]({urljoin(cfg.UPSTREAM_STAC, p)})", why] for p, (t, why) in cfg.EXCLUDED.items()]
    excl.append([f"[{cfg.RAPIDAI4EO['title']}]({cfg.RAPIDAI4EO['page']})", cfg.RAPIDAI4EO["why"]])
    dropped = st.dropped
    drop_text = ("none" if not dropped else
                 f"{plural(len(dropped), 'asset')}: " + "; ".join(
                     f"`{d.split()[0]}` `{d.split()[1]}`" for d in dropped[:12])
                 + ("; and the rest in the build report" if len(dropped) > 12 else ""))
    # A single-file collection has no items and no index (PORTO-CORE-017).
    with_items = cfg.indexed(built)
    claim_rows = ", ".join(f"({sql_str(c)}, {len(built[c])})" for c in with_items)
    indexes = ",\n  ".join(sql_str(items_url(c)) for c in with_items)
    values = {
        "@COLLECTIONS@": table(["Collection", "Id", "Licence", "Items", "Acquired (UTC)"], rows),
        "@EXCLUDED@": table(["Upstream child", "Why it is not here"], excl),
        "@DROPPED@": drop_text,
        "@ITEM_INDEXES@": indexes,
        "@COUNTS@": f"{sum(len(built[c]) for c in with_items):,} items in "
                    f"{plural(len(with_items), 'collection')}, and "
                    f"{plural(len(built) - len(with_items), 'single-file collection')}",
        "@COUNT_CLAIM@": ("<!-- claim check: the items per collection in the table above\n"
                          f"WITH claim(c, n) AS (VALUES {claim_rows}),\n"
                          f"data AS (SELECT collection AS c, count(*) AS n FROM read_parquet([\n  {indexes}\n"
                          "], union_by_name = true) GROUP BY 1)\n"
                          "SELECT * FROM claim FULL JOIN data USING (c) "
                          "WHERE claim.n IS DISTINCT FROM data.n\n-->"),
    }
    for key, value in values.items():
        text = text.replace(key, value)
    left = [p for p in PLACEHOLDERS if p in text]
    if left:
        raise SystemExit(f"build failed: {name} kept {left}")
    return text
