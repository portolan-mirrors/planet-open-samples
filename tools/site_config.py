"""Fixed values for the build: URLs, providers, licences and the collections.

One home for each value. tools/fetch_upstream.py, tools/build.py, tools/docs.py,
tools/overviews.py and tools/build_indexes.py import it.
"""
from __future__ import annotations

SLUG = "planet-open-samples"
PUBLIC_BASE = f"https://data.source.coop/portolan-mirrors/{SLUG}"
SOURCE_COOP_PAGE = f"https://source.coop/portolan-mirrors/{SLUG}"
REPO_URL = f"https://github.com/portolan-mirrors/{SLUG}"
CONTACT_EMAIL = "nissim@radiant.earth"
BROWSER_PREFIX = "https://browser.portolan-sdi.org/#/external/"

CATALOG_ID = SLUG
CATALOG_TITLE = "Planet open STAC samples (Creative Commons)"
STAC_VERSION = "1.1.0"

UPSTREAM_STAC = "https://www.planet.com/data/stac/"
UPSTREAM_ROOT = UPSTREAM_STAC + "catalog.json"
UPSTREAM_BROWSER = UPSTREAM_STAC + "browser/"
# Children of Planet's root that this mirror does not carry, and why. The
# fetch never reads below them. A root child that is neither here nor the
# top directory of a COLLECTIONS source is reported (new_children.json)
# and not read either; each weekly sync opens or updates an issue naming
# it until a maintainer reviews its licence and adds it here or to
# COLLECTIONS. An unmapped collection inside a mirrored sample still fails
# the build.
EXCLUDED = {
    "tanager-core-imagery/catalog.json": (
        "Planet Tanager Sample Products",
        "Mirrored separately, with its HDF5 converted to Zarr, as "
        "[planet-tanager-core-imagery](https://source.coop/portolan-mirrors/planet-tanager-core-imagery)."),
    "disasters/collection.json": (
        "Planet Disaster Data (small sample)",
        "The licence is unclear. The STAC collection names CC-BY-SA-4.0, but "
        "its own description and the Hurricane Harvey catalog say the imagery "
        "is \"either CC-BY-SA or CC-BY-NC\", and Planet's "
        "[Disaster Data page](https://www.planet.com/disasterdata/) says "
        "\"All data provided via this program are subject to a CC-BY-NC "
        "license, unless otherwise stated.\""),
}
# Planet's root links RapidAI4EO as `related`, not as a child.
RAPIDAI4EO = {
    "title": "RapidAI4EO",
    "stac": "https://radiantearth.blob.core.windows.net/mlhub/rapidai4eo/stac-v1.0/catalog.json",
    "page": "https://source.coop/planet/rapidai4eo",
    "why": "Not mirrored. Its Planet Fusion imagery is CC BY-NC-SA 3.0 "
           "(non-commercial), its STAC gives `proprietary` for the "
           "Sentinel-2 and CORINE collections, and the corpus holds tens of "
           "millions of files at 500,000 sites.",
}
TANAGER_MIRROR = "https://data.source.coop/portolan-mirrors/planet-tanager-core-imagery/catalog.json"

COG_TYPE = "image/tiff; application=geotiff; profile=cloud-optimized"
GEOTIFF_TYPE = "image/tiff; application=geotiff"
PORTOLAN_SCHEMA = "https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json"
FILE_EXT = "https://stac-extensions.github.io/file/v2.1.0/schema.json"
FILE_EXT_OLD = "https://stac-extensions.github.io/file/v2.0.0/schema.json"
WEB_MAP_EXT = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
ATTRIBUTION_EXT = "https://stac-extensions.github.io/attribution/v0.1.0/schema.json"
RASTER_EXT = "https://stac-extensions.github.io/raster/v2.0.0/schema.json"
TABLE_EXT = "https://stac-extensions.github.io/table/v1.2.0/schema.json"

# The hosts Planet's STAC points at. SpaceNet's hrefs are s3:// URIs to a
# public bucket in us-east-1; the mirror writes them as HTTPS (PORTO-CORE-023).
S3_REWRITES = {"s3://spacenet-dataset/": "https://spacenet-dataset.s3.amazonaws.com/"}
SN7_BUCKET = "spacenet-dataset"
SN7_PREFIX = "spacenet/SN7_buildings/"
# Converted copies of upstream GeoTIFFs that fail the COG check are written
# here (tools/convert_cogs.py), beside the catalog in the same product.
COG_COPIES = f"{PUBLIC_BASE}/data/cog/"

LICENSES = {
    "CC-BY-4.0": ("Creative Commons Attribution 4.0 International",
                  "https://creativecommons.org/licenses/by/4.0/"),
    "CC-BY-SA-4.0": ("Creative Commons Attribution-ShareAlike 4.0 International",
                     "https://creativecommons.org/licenses/by-sa/4.0/"),
}

PLANET = {"name": "Planet Labs PBC", "roles": ["producer", "licensor"],
          "url": "https://www.planet.com"}
HOST = {"name": "Portolan Mirrors on Source Cooperative", "roles": ["host"],
        "url": SOURCE_COOP_PAGE, "email": CONTACT_EMAIL}
GEOFOX = {"name": "Geofox.ai", "roles": ["processor"], "url": "https://geofox.ai/"}
SPACENET = {"name": "SpaceNet LLC", "roles": ["producer", "licensor", "processor"],
            "url": "https://spacenet.ai/"}
PLANET_IMAGERY = {"name": "Planet Labs PBC", "roles": ["producer"],
                  "url": "https://www.planet.com",
                  "description": "Planet satellite imagery monthly basemaps "
                                 "(SpaceNet 7 catalog description)."}

CNG_AWARDS = "https://medium.com/radiant-earth-insights/cloud-native-geospatial-sprint-awards-bounties-4f929727aa9c"
L1A_GUIDE = "https://assets.planet.com/docs/Planet_Basic_L1A_All-Frames_User_Guide.pdf"
OPEN_CANADA_PAGE = "https://www.planet.com/canada/open-data/"
SN7_PAGE = "https://spacenet.ai/sn7-challenge/"
SN7_REGISTRY = "https://registry.opendata.aws/spacenet/"
SN7_BLOG = "https://medium.com/the-downlinq/the-spacenet-7-multi-temporal-urban-development-challenge-dataset-release-9e6e5f65c8d5"
PLANET_UNIVERSITY = "https://university.planet.com/"

# Attribution, quoted from the upstream STAC where Planet gives one.
OPEN_CANADA_ATTRIBUTION = (
    "\"Open Canada STAC Data, available at https://www.planet.com/data/stac "
    "© [YEAR] Planet Labs PBC. All Rights Reserved\", prefaced with "
    "\"Adapted from...\" for adapted material, where [YEAR] is the capture year "
    "(the Open Canada catalog description)")
PLANET_ATTRIBUTION = "© Planet Labs PBC, with the licence named"
SN7_ATTRIBUTION = ("\"The SpaceNet Dataset by SpaceNet Partners is licensed under a "
                   "Creative Commons Attribution-ShareAlike 4.0 International "
                   f"License\" ([SpaceNet 7]({SN7_PAGE}))")



def attribution(cid: str) -> str:
    """The plain-text `attribution` of a collection (Attribution extension).
    Open Canada's is Planet's own wording, from its catalog description;
    SpaceNet's is SpaceNet's licence notice; Planet gives none for the
    other samples, so the mirror names the producer and the licence."""
    c = COLLECTIONS[cid]
    if c["group"] == "open-canada":
        return ("Open Canada STAC Data, available at https://www.planet.com/data/stac "
                "© [YEAR] Planet Labs PBC. All Rights Reserved. ([YEAR]: the year "
                "the data was captured. Preface adapted material with \"Adapted from...\".)")
    if c["group"] == "spacenet-7":
        return ("The SpaceNet Dataset by SpaceNet Partners is licensed under a Creative "
                "Commons Attribution-ShareAlike 4.0 International License. Imagery © Planet Labs PBC.")
    extra = ", 3D products by Geofox.ai" if GEOFOX in c["providers"] else ""
    return f"© Planet Labs PBC{extra}, {c['license']}"


# --------------------------------------------------------------------------
# Groups: the subcatalogs under the root, in the order the root lists them.
# Small groups first, so a crawler with a node budget (the catalog grader
# stops at a few hundred) reaches every collection.
# --------------------------------------------------------------------------
GROUPS = {
    "open-skysat": {
        "title": "Open SkySat Data (Cloud Native Geospatial Awards)",
        "upstream": "open-skysat-data/collection.json",
        "license": "CC-BY-4.0",
    },
    "planet-university": {
        "title": "Planet University open data",
        "upstream": "education/catalog.json",
        "license": None,
    },
    "open-canada": {
        "title": "Open Canada: Fort McKay",
        "upstream": "open-canada/catalog.json",
        "license": "CC-BY-SA-4.0",
    },
    "spacenet-7": {
        "title": "SpaceNet 7 imagery and building labels",
        "upstream": "spacenet7/catalog.json",
        "license": "CC-BY-SA-4.0",
    },
}

# One entry per mirrored collection. `sources` are the upstream documents
# (paths under UPSTREAM_STAC) whose `item` links make the collection.
# `name` is a short label; `about` is a sentence quoted or closely
# paraphrased from the upstream description named in `about_from`.
# `overview` names the asset tools/overviews.py renders, `stretch` its
# display range (None = 8-bit visual), `colormap` for a single band.
COLLECTIONS: dict[str, dict] = {
    "skysat-cng-scenes": {
        "group": "open-skysat", "name": "SkySat award scenes",
        "title": "Open SkySat: four Cloud Native Geospatial Award scenes",
        "sources": ["open-skysat-data/collection.json"],
        "upstream": "open-skysat-data/collection.json",
        "license": "CC-BY-4.0", "providers": [PLANET],
        "overview": "visual:ortho_visual",
    },
    "skysat-sp-crater": {
        "group": "open-skysat", "name": "SP Crater",
        "title": "Open SkySat: SP Crater, Arizona, stereo and 3D",
        "sources": ["open-skysat-data/sp-crater/catalog.json",
                    "open-skysat-data/sp-crater/stereo.json"],
        "upstream": "open-skysat-data/sp-crater/catalog.json",
        "license": "CC-BY-4.0", "providers": [PLANET, GEOFOX],
        "overview": "ortho-rgb",
    },
    "skysat-san-francisco": {
        "group": "open-skysat", "name": "San Francisco",
        "title": "Open SkySat: San Francisco, California, stereo and 3D",
        "sources": ["open-skysat-data/san-francisco/catalog.json",
                    "open-skysat-data/san-francisco/stereo.json"],
        "upstream": "open-skysat-data/san-francisco/catalog.json",
        "license": "CC-BY-4.0", "providers": [PLANET, GEOFOX],
        "overview": "ortho-rgb",
    },
    "skysat-cocabamba": {
        "group": "open-skysat", "name": "Cocabamba",
        "title": "Open SkySat: Cocabamba, Peru, stereo and 3D",
        "sources": ["open-skysat-data/cocabamba-peru/catalog.json",
                    "open-skysat-data/cocabamba-peru/stereo.json"],
        "upstream": "open-skysat-data/cocabamba-peru/catalog.json",
        "license": "CC-BY-4.0", "providers": [PLANET, GEOFOX],
        "overview": "ortho-rgb",
    },
    "skysat-angkor-wat": {
        "group": "open-skysat", "name": "Angkor Wat",
        "title": "Open SkySat: Angkor Wat, Cambodia, stereo and 3D",
        "sources": ["open-skysat-data/angkor-wat/catalog.json",
                    "open-skysat-data/angkor-wat/stereo.json"],
        "upstream": "open-skysat-data/angkor-wat/catalog.json",
        "license": "CC-BY-4.0", "providers": [PLANET, GEOFOX],
        "overview": "ortho-rgb",
    },
    "skysat-walvis-bay": {
        "group": "open-skysat", "name": "Walvis Bay",
        "title": "Open SkySat: Walvis Bay, Namibia, rapid revisit",
        "sources": ["open-skysat-data/walvis-bay/catalog.json"],
        "upstream": "open-skysat-data/walvis-bay/catalog.json",
        "license": "CC-BY-4.0", "providers": [PLANET],
        "overview": "visual:ortho_visual",
    },
    "panama-bloom": {
        "group": "planet-university", "name": "Panama Bloom",
        "title": "Planet University: Panama Bloom (PlanetScope)",
        "sources": ["education/bloom/collection.json"],
        "upstream": "education/bloom/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "3B_Visual_tif",
    },
    "pembamoto-regreening": {
        "group": "planet-university", "name": "Pembamoto Regreening",
        "title": "Planet University: Pembamoto Regreening (PlanetScope and SkySat)",
        "sources": ["education/pembamoto/collection.json"],
        "upstream": "education/pembamoto/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "3B_AnalyticMS_SR_file_format_tif", "stretch": (0, 2000),
        "bands": (3, 2, 1),
    },
    "brandenburg-agriculture": {
        "group": "planet-university", "name": "Brandenburg Agriculture",
        "title": "Planet University: Brandenburg Agriculture (Analysis-Ready PlanetScope)",
        "sources": ["education/brandenburg/collection.json"],
        "upstream": "education/brandenburg/collection.json",
        "license": "CC-BY-4.0", "providers": [PLANET],
        "overview": "sr", "stretch": (0, 2000), "bands": (3, 2, 1),
        # One scene, one file: the COG is a collection asset and there is no
        # item (PORTO-CORE-017, rashid PTL-COL-001), so no item index either.
        "single_file": True,
    },
    "fusion-nebraska-2021": {
        "group": None, "name": "Fusion Nebraska 2021",
        "title": "Planet Fusion daily surface reflectance, Nebraska tile 14N 29E-188N, 2021",
        "sources": ["fusion/14N/29E-188N/collection.json"],
        "upstream": "fusion/14N/29E-188N/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "sr", "stretch": (0, 2000), "bands": (3, 2, 1),
    },
    "ft-mckay-psscene": {
        "group": "open-canada", "name": "PlanetScope",
        "title": "Open Canada, Fort McKay: PlanetScope 8-band scenes",
        "sources": ["open-canada/ft-mckay/psscene/collection.json"],
        "upstream": "open-canada/ft-mckay/psscene/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "sr", "stretch": (0, 2000), "bands": (6, 4, 2),
    },
    "ft-mckay-skysat": {
        "group": "open-canada", "name": "SkySat",
        "title": "Open Canada, Fort McKay: SkySat scenes",
        "sources": ["open-canada/ft-mckay/skysat/collection.json"],
        "upstream": "open-canada/ft-mckay/skysat/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "visual",
    },
    "ft-mckay-tanager": {
        "group": "open-canada", "name": "Tanager",
        "title": "Open Canada, Fort McKay: Tanager hyperspectral radiance",
        "sources": ["open-canada/ft-mckay/tanager/collection.json"],
        "upstream": "open-canada/ft-mckay/tanager/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": None,
    },
    "ft-mckay-arps": {
        "group": "open-canada", "name": "Analysis-Ready PlanetScope",
        "title": "Open Canada, Fort McKay: Analysis-Ready PlanetScope",
        "sources": ["open-canada/ft-mckay/arps/collection.json"],
        "upstream": "open-canada/ft-mckay/arps/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "sr", "stretch": (0, 2000), "bands": (3, 2, 1),
    },
    "ft-mckay-fc-diligence": {
        "group": "open-canada", "name": "Forest Carbon Diligence",
        "title": "Open Canada, Fort McKay: Forest Carbon Diligence (30 m)",
        "sources": ["open-canada/ft-mckay/fc-diligence/collection.json"],
        "upstream": "open-canada/ft-mckay/fc-diligence/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "ch", "stretch": None, "colormap": "viridis",
    },
    "ft-mckay-fc-monitoring": {
        "group": "open-canada", "name": "Forest Carbon Monitoring",
        "title": "Open Canada, Fort McKay: Forest Carbon Monitoring (3 m)",
        "sources": ["open-canada/ft-mckay/fc-monitoring/collection.json"],
        "upstream": "open-canada/ft-mckay/fc-monitoring/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "ch", "stretch": None, "colormap": "viridis",
    },
    "ft-mckay-crop-biomass": {
        "group": "open-canada", "name": "Crop Biomass",
        "title": "Open Canada, Fort McKay: Crop Biomass",
        "sources": ["open-canada/ft-mckay/crop-biomass/collection.json"],
        "upstream": "open-canada/ft-mckay/crop-biomass/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "cb", "stretch": None, "colormap": "YlGn",
    },
    "ft-mckay-swc": {
        "group": "open-canada", "name": "Soil Water Content",
        "title": "Open Canada, Fort McKay: Soil Water Content",
        "sources": ["open-canada/ft-mckay/swc/collection.json"],
        "upstream": "open-canada/ft-mckay/swc/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "swc", "stretch": None, "colormap": "Blues",
    },
    "ft-mckay-lst": {
        "group": "open-canada", "name": "Land Surface Temperature",
        "title": "Open Canada, Fort McKay: Land Surface Temperature",
        "sources": ["open-canada/ft-mckay/lst/collection.json"],
        "upstream": "open-canada/ft-mckay/lst/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [PLANET],
        "overview": "lst", "stretch": None, "colormap": "inferno",
    },
    "sn7-train-source": {
        "group": "spacenet-7", "name": "SN7 training imagery",
        "title": "SpaceNet 7: training imagery (Planet monthly basemaps)",
        "sources": ["spacenet7/sn7_train_source/collection.json"],
        "upstream": "spacenet7/sn7_train_source/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [SPACENET, PLANET_IMAGERY],
        "overview": "mosaic",
    },
    "sn7-train-labels": {
        "group": "spacenet-7", "name": "SN7 training labels",
        "title": "SpaceNet 7: training building footprint labels",
        "sources": ["spacenet7/sn7_train_labels/collection.json"],
        "upstream": "spacenet7/sn7_train_labels/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [SPACENET, PLANET_IMAGERY],
        "overview": None,
    },
    "sn7-test-source": {
        "group": "spacenet-7", "name": "SN7 test imagery",
        "title": "SpaceNet 7: test imagery (Planet monthly basemaps)",
        "sources": ["spacenet7/sn7_test_source/collection.json"],
        "upstream": "spacenet7/sn7_test_source/collection.json",
        "license": "CC-BY-SA-4.0", "providers": [SPACENET, PLANET_IMAGERY],
        "overview": "mosaic",
    },
}


def single_file(cid: str) -> bool:
    return bool(COLLECTIONS[cid].get("single_file"))


def indexed(cids) -> list[str]:
    """The collections that publish an items.parquet."""
    return [c for c in cids if not single_file(c)]


def browser_url(rel_path: str) -> str:
    return BROWSER_PREFIX + f"{PUBLIC_BASE}/{rel_path}".removeprefix("https://")


def source_url(rel_path: str) -> str:
    """The Source Cooperative page that renders a published Markdown file."""
    return f"{SOURCE_COOP_PAGE}/{rel_path}"


def collection_path(cid: str) -> str:
    """A collection's directory under the root: in its group, or at the top
    level for a sample that is one collection (Fusion)."""
    group = COLLECTIONS[cid]["group"]
    return f"{group}/{cid}" if group else cid


# The root's children, in order: groups and top-level collections.
ROOT_ORDER = ["open-skysat", "planet-university", "fusion-nebraska-2021",
              "open-canada", "spacenet-7"]


def http_href(href: str) -> str:
    for old, new in S3_REWRITES.items():
        if href.startswith(old):
            return new + href[len(old):]
    return href


def is_geotiff(href: str) -> bool:
    return href.lower().split("?")[0].endswith((".tif", ".tiff"))
