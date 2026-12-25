# AGENTS.md: Planet open STAC samples

Guidance for agents and scripts that read this catalog. Every fact here is quoted from Planet's STAC or measured from the published files, with the query beside it. The [README](README.md) says what the data is; this file says how to read it.

The root is `https://data.source.coop/portolan-mirrors/planet-open-samples/catalog.json`.

## Layout

```text
catalog.json
<group>/catalog.json                          open-skysat, planet-university, open-canada, spacenet-7
<group>/<collection>/collection.json          one sample site or product
<group>/<collection>/items.parquet            stac-geoparquet copy of the items (one row per item)
<group>/<collection>/footprints.pmtiles       item footprints (layer "footprints") and centres ("centres")
<group>/<collection>/overview.tif             8-bit RGBA preview in Web Mercator; overview.pmtiles holds its tiles
<group>/<collection>/styles/*.json            MapLibre styles; the default has the `default` role
<group>/<collection>/[<year>/[<month>/[part-<n>/]]]<item>/<item>.json
fusion-nebraska-2021/...                      the one top-level collection
data/cog/<host>/<path>                        COG copies of upstream GeoTIFFs that are not COGs
_sources/assets.parquet                       size, MD5, ETag and HTTP status of every upstream asset
_sources/cogs.parquet, converted.parquet      the COG check of every GeoTIFF, and the COG copies made
_sources/overviews/<collection>.json          what each overview was drawn from (items, asset, stretch, digest)
```

Query the `items.parquet` of a collection rather than walking the item JSON. One collection, `planet-university/brandenburg-agriculture`, is a single file: its COG is a collection asset, and it has no items and no index. The subcatalogs only split long lists for browsing (no catalog lists 20 or more children).

## The item indexes

Each row is one STAC item. The columns that every index has:

| Column | Meaning |
|---|---|
| `id` | Planet's item id (SpaceNet's for SpaceNet 7). Unique within a collection, not across the catalog. |
| `collection` | This mirror's collection id. |
| `geometry`, `bbox` | Footprint, WGS 84 longitude and latitude. The index bbox is 2D; the Open SkySat 3D items keep their heights in the item JSON. |
| `datetime` | Acquisition time, UTC. Null on the Open SkySat 3D items, which have `start_datetime` and `end_datetime` instead. |
| `assets` | A struct keyed by asset key; each value has `href`, `type`, `roles`, `title`, `file:size` and `file:checksum`. A key an item lacks is null. |
| `links` | Absolute links, including `canonical`, the upstream item. |

Other columns are Planet's item properties, which differ by sample: `platform`, `constellation`, `gsd`, `eo:cloud_cover`, `proj:code`, `view:*`, and Planet's own `pl:*` fields (`pl:item_type`, `pl:quality_category`, `pl:clear_percent` and others) where Planet gives them. Pass `union_by_name = true` to read several indexes at once:

```sql
SELECT collection, count(*) AS items, min(coalesce(datetime, start_datetime)) AS first
FROM read_parquet([
  @ITEM_INDEXES@
], union_by_name = true)
GROUP BY collection
ORDER BY first;
```

An asset key with a colon needs double quotes in SQL: `assets."visual:ortho_visual".href`.

## Hosts and reads

- Planet's files are on `https://storage.googleapis.com/open-cogs/planet-stac/`. SpaceNet's are on `https://spacenet-dataset.s3.amazonaws.com/`, a public bucket: read it anonymously (`--no-sign-request`, or `AWS_NO_SIGN_REQUEST=YES` in GDAL). Both answer range requests.
- The COG copies are on `https://data.source.coop/portolan-mirrors/planet-open-samples/data/cog/`. Use the asset `href`; never build a URL from an id.
- `file:checksum` is an MD5 multihash: drop the `d50110` prefix to get the hex MD5.

## Quirks

- Rasters are in each scene's own projected CRS, usually a UTM zone (`proj:code` where Planet gives it; this mirror upgrades Planet's `proj:epsg` to projection v2). The footprints are WGS 84. Reproject a point into the raster's CRS before you sample it.
- The SkySat `all-frames` assets are ZIP archives of L1A frames, several GB each; Planet's [L1A guide](https://assets.planet.com/docs/Planet_Basic_L1A_All-Frames_User_Guide.pdf) explains them. Check `file:size` before you download.
- Open Canada products are on one area, so their footprints overlap almost exactly. Filter by time, not by place.
- Planet's `pl:*` properties use Planet's [STAC extension](https://planetlabs.github.io/stac-extension/); this mirror passes them through unchanged.
