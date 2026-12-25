# Planet open STAC samples: a Portolan mirror

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/planet-open-samples/catalog.json) ·
[Source repository](https://github.com/portolan-mirrors/planet-open-samples) ·
[Report a problem](https://github.com/portolan-mirrors/planet-open-samples/issues) ·
[Hosting repository](https://source.coop/portolan-mirrors/planet-open-samples)

This repository builds a [Portolan](https://www.portolan-sdi.org/) catalog of
the openly licensed samples in [Planet's STAC catalog](https://www.planet.com/data/stac/catalog.json)
(portolan-data issue 170): Open SkySat collects and 3D sites, the Planet
University lab scenes, a year of Planet Fusion over one Nebraska tile, the
Open Canada products over Fort McKay, and the SpaceNet 7 basemaps and
building labels. It publishes to
[Source Cooperative](https://source.coop/portolan-mirrors/planet-open-samples)
at `https://data.source.coop/portolan-mirrors/planet-open-samples/catalog.json`.
Contact: [nissim@radiant.earth](mailto:nissim@radiant.earth).

The files stay where Planet's STAC points: Planet's Google Cloud bucket
(`open-cogs/planet-stac`) and SpaceNet's public AWS bucket
(`spacenet-dataset`). The catalog links them in place. This mirror hosts the
STAC JSON, one stac-geoparquet item index per collection, footprint tiles,
an overview per imagery collection, styles, thumbnails, docs, and lossless
COG copies of the upstream GeoTIFFs that are not cloud-optimized.

## What is mirrored, and what is not

The licence differs by sample. Each collection carries its own `license`,
a `license` link and an `attribution` (Attribution extension): CC BY 4.0
for Open SkySat and the Brandenburg exercise, CC BY-SA 4.0 for the rest.
Left out, and listed in the published README with the reason:

- **Tanager Core Imagery**, already mirrored as
  [planet-tanager-core-imagery](https://source.coop/portolan-mirrors/planet-tanager-core-imagery);
  the root links it (`related`).
- **Disasters**. The STAC says CC BY-SA 4.0, but its description says the
  data is "either CC-BY-SA or CC-BY-NC" and Planet's
  [disaster data page](https://www.planet.com/disasterdata/) says "All data
  provided via this program are subject to a CC-BY-NC license, unless
  otherwise stated". Unclear, so not mirrored.
- **RapidAI4EO** (portolan-data issue 216), which Planet's root does not
  list: its Planet Fusion imagery is CC BY-NC-SA, the Sentinel-2 and label
  collections say `proprietary`, and it is about 500,000 sites. It is
  already on Source Cooperative at
  [planet/rapidai4eo](https://source.coop/planet/rapidai4eo); the root links
  it (`related`).

## What the build does

`tools/build.py` reads Planet's STAC (fetched by `tools/fetch_upstream.py`),
maps every upstream collection and item to one of 22 collections in four
groups (`tools/site_config.py`) and fails on an unmapped or vanished
document or a duplicate id. It then:

- adds `file:size` and an MD5 `file:checksum` (multihash `d50110`) to every
  asset from the host's own MD5: `x-goog-hash` on Google Cloud Storage, the
  single-part ETag in SpaceNet's bucket listing. No file is downloaded to
  hash it;
- types a GeoTIFF as a COG only if it passed rio-cogeo's validator
  (`tools/cog_check.py`). The 2,282 that fail (mostly the SpaceNet 7
  mosaics and the Fusion QA layers, 12.2 GB) get a lossless COG copy
  (`tools/convert_cogs.py`) as the data asset, with the original kept as
  the `<key>-source` asset;
- upgrades the items to projection v2.0.0 and STAC 1.1 `bands`, describes
  every asset, repairs the SpaceNet 7 label hrefs (Planet's
  `<image>.tif_Buildings.geojson` keys do not exist; the bucket listing has
  `<image>_Buildings.geojson`), drops the assets whose files do not exist
  and a TIFF-typed asset that points at an XML file, and gives the San
  Francisco point cloud the San Francisco footprint (upstream it carries
  SP Crater's);
- groups collections with 20 or more items into year, month and part
  subcatalogs, so no catalog lists 20 or more children;
- writes every README and AGENTS.md below the root from `tools/docs.py`,
  with the counts computed and a claim check beside each.

`tools/overviews.py` draws an 8-bit RGBA overview per imagery collection
from the newest file at each place, and `tools/build_indexes.py` writes the
item indexes, footprint tiles, overview tiles and styles, and checksums the
files this mirror hosts.

## Items per collection

The check that portolan-data issue 170 asks for: a DuckDB query over the
item indexes counts the items per collection. Run on the build, 25
December 2026:

```sql
SELECT collection, count(*) AS items
FROM read_parquet('build/catalog/**/items.parquet', union_by_name = true)
GROUP BY collection ORDER BY items DESC;
```

```text
┌────────────────────────┬───────┐
│       collection       │ items │
│        varchar         │ int64 │
├────────────────────────┼───────┤
│ ft-mckay-lst           │  4200 │
│ ft-mckay-swc           │  2100 │
│ sn7-train-source       │  1423 │
│ sn7-train-labels       │  1423 │
│ sn7-test-source        │   466 │
│ fusion-nebraska-2021   │   365 │
│ ft-mckay-crop-biomass  │   364 │
│ ft-mckay-arps          │   222 │
│ ft-mckay-psscene       │    11 │
│ ft-mckay-fc-monitoring │     8 │
│ skysat-sp-crater       │     7 │
│ skysat-cocabamba       │     7 │
│ skysat-angkor-wat      │     7 │
│ skysat-san-francisco   │     7 │
│ ft-mckay-skysat        │     7 │
│ skysat-cng-scenes      │     4 │
│ skysat-walvis-bay      │     4 │
│ ft-mckay-fc-diligence  │     3 │
│ ft-mckay-tanager       │     2 │
│ pembamoto-regreening   │     2 │
│ panama-bloom           │     2 │
└────────────────────────┴───────┘
  21 rows              2 columns
```

The Brandenburg exercise is a single-file collection with no items, so it has no index and no row.

## Layout

| Path | Tracked | What |
|---|---|---|
| `catalog/` | yes | Root `catalog.json`, `README.md` and `AGENTS.md` (with placeholders), the icon, the collection thumbnails |
| `tools/` | yes | Fetch, COG check and conversion, build, docs, overviews, indexes, thumbnails, sync, publish |
| `sync/state.json` | yes | The sync record: the upstream digests, the table digests, and per collection the items digest and `updated` |
| `sources/` | no | Planet's STAC, the SpaceNet 7 listing, `assets.parquet`, `cogs.parquet`, `converted.parquet` |
| `staging/data/cog/` | no | The COG copies, uploaded to `data/cog/` |
| `build/catalog/` | no | The published catalog |

## Rebuild and publish

```bash
PY=.venv/bin/python   # uv venv --python 3.12 .venv && uv pip install -r requirements.txt
env -u AWS_PROFILE $PY tools/fetch_upstream.py   # sources/: STAC, HEADs, SpaceNet listing, published tables
env -u AWS_PROFILE $PY tools/cog_check.py        # COG validation of new or replaced GeoTIFFs
env -u AWS_PROFILE $PY tools/convert_cogs.py     # COG copies of the ones that fail
$PY tools/build.py                               # build/catalog/: STAC and docs
env -u AWS_PROFILE $PY tools/overviews.py        # build/overviews/: one overview per imagery collection
$PY tools/build_indexes.py                       # items.parquet, footprints, overview tiles, styles, checksums
$PY tests/run_all.py                             # gates: tests, links, rashid, STAC schemas
$PY tests/test_queries.py                        # every documented query, against the build
```

The tools also need GDAL (`gdal_translate`, `gdaladdo`) and tippecanoe, and
the gates need rashid (in `requirements.txt`) and Node with
`npm install --global stac-node-validator@2.0.0`, as in `ci.yml`. All reads
are anonymous; with `AWS_PROFILE` set globally, run them under
`env -u AWS_PROFILE`.

After a style change, re-render the thumbnails with `tools/thumbnails.sh`
(needs a running chiitiler) and look at each image. Then run
`tools/build.py` and `tools/build_indexes.py` again, so the thumbnail
checksums match the new bytes, and commit the images. `tools/make_icon.py`
draws the icon from four overviews.

CI writes to the real bucket (`write_prefix` in `catalog.publish.yaml`)
with the org OIDC role. A maintainer publishes a docs or build change by
hand through the Source Cooperative gateway, with the `source-coop-proxy`
AWS profile (its `credential_process` is `source-coop creds`; never export
the credentials into the shell). The dry run uses the same endpoint and
credentials as the upload, so it lists what the upload will change. Data
first, then metadata:

```bash
export PUBLISH_WRITE_PREFIX=s3://portolan-mirrors/planet-open-samples
export PUBLISH_ENDPOINT_URL=https://data.source.coop
AWS_PROFILE=source-coop-proxy $PY tools/upload_data.py             # dry run
AWS_PROFILE=source-coop-proxy $PY tools/upload_data.py --confirm   # COG copies
AWS_PROFILE=source-coop-proxy $PY tools/publish.py                 # dry run
AWS_PROFILE=source-coop-proxy $PY tools/publish.py --confirm       # catalog
```

## How this mirror stays current

Planet states no update schedule for these samples, and they change rarely.
So `.github/workflows/sync.yml` runs weekly, Tuesdays at 05:23 UTC, with no
person or agent in the loop:

1. **Probe.** `tools/sync.py probe` runs `tools/fetch_upstream.py`: it
   reads every STAC document under Planet's root (about 10,700 small JSON
   files), sends a HEAD request for each linked file outside SpaceNet's
   bucket, and lists the SpaceNet 7 prefix (about 10 LIST requests). It
   downloads no data file. It compares three digests (the STAC documents;
   each file's status, size, MD5 and ETag; the SpaceNet listing) with
   `upstream` in `sync/state.json`. Equal means nothing changed, and the
   run ends.
2. **Prepare.** `tools/sync.py prepare` checks and converts only the
   GeoTIFFs whose ETag is new (the published `cogs.parquet` and
   `converted.parquet` seed the tables), and builds. The build hashes each
   collection's items and compares the hash with the state, so it knows
   which collections changed and gives only those a new `updated`. It
   redraws the overviews whose files changed and reuses the published ones
   otherwise (`_sources/overviews/*.json` holds their digests). It writes
   the new state.
3. **Gate.** `tests/run_all.py`, the same gates as `ci.yml`.
4. **Publish.** The job assumes the org role
   `arn:aws:iam::939788573396:role/source-coop-portolan-mirrors` through
   GitHub OIDC. It needs no repository secret. `tools/upload_data.py`
   uploads new COG copies, then `tools/publish.py` uploads the catalog
   files whose bytes changed.
5. **Check.** A separate job, with no cloud credentials, runs
   `tests/test_queries.py --live`: every documented query and claim check
   against the bucket.
6. **Commit.** A second job, with write access to the repository and no
   cloud credentials, commits `sync/state.json` to `main`.

A failed run opens the issue "Scheduled sync failed", or comments on it. A
new child of Planet's root opens "Upstream lists a sample this mirror does
not carry": it is never mirrored before a maintainer reviews its licence.
Run the workflow by hand with `force` to rebuild and republish without an
upstream change, or with `dry_run` to see which collections changed.
Locally:

```bash
env -u AWS_PROFILE $PY tools/sync.py probe
env -u AWS_PROFILE $PY tools/sync.py prepare --dry-run
```

If the commit job fails after a publish, the bucket is ahead of git. The
sync job saved the state it published from as the run's `sync-state`
artifact (kept 30 days). Re-run the failed commit job, or download the
artifact and commit its `state.json` as `sync/state.json` in a pull
request; that is the one time the file is written by hand, and the bytes
must be the artifact's. If the artifact has expired, run the workflow with
`force`: it rebuilds, republishes only differing bytes, and records the
state again.

Things the sync does not do:

- It does not adapt the build to a new upstream shape. A new collection
  inside a mirrored sample, a duplicate id or a vanished document fails the
  build, so the run fails and opens the issue.
- It does not re-render thumbnails, which need chiitiler and a person to
  look at them.
- It never deletes from the bucket. An item Planet removes disappears from
  the catalog and the indexes; its old JSON stays in the bucket until a
  maintainer removes it.
