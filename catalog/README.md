# Planet open STAC samples (Creative Commons)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/planet-open-samples/catalog.json) · [Source repository](https://github.com/portolan-mirrors/planet-open-samples) · [Report a problem](https://github.com/portolan-mirrors/planet-open-samples/issues) · [Hosting repository](https://source.coop/portolan-mirrors/planet-open-samples)

Planet Labs PBC publishes a small [STAC catalog](https://www.planet.com/data/stac/catalog.json) of imagery and products under Creative Commons licences. Planet describes it as "the STAC Catalog for data licensed under Creative Commons provided by Planet Labs PBC". This catalog mirrors the samples whose licence is clear and open, with each collection's licence and attribution beside it.

What a reader gets here:

- **Open SkySat**: 50 cm SkySat collects tasked for the [Cloud Native Geospatial Awards](https://medium.com/radiant-earth-insights/cloud-native-geospatial-sprint-awards-bounties-4f929727aa9c), four of them stereo sites with a digital surface model, a point cloud (COPC) and a true ortho made by [Geofox.ai](https://geofox.ai/).
- **Planet University**: the PlanetScope and SkySat scenes behind three [Planet University](https://university.planet.com/) lab exercises.
- **Planet Fusion**: 2021 of what Planet calls "a daily, cloud-free, surface reflectance product", at 3 m, for one 24 by 24 km UTM tile in Nebraska.
- **Open Canada**: Planet products over Fort McKay, Alberta, one collection each, from PlanetScope, SkySat and Tanager scenes to soil water content, land surface temperature, crop biomass and forest carbon.
- **SpaceNet 7**: monthly Planet basemaps of what SpaceNet calls "~100 unique geographies", with building footprint labels for the training areas.

@COUNTS@. The imagery stays in Planet's Google Cloud bucket and in SpaceNet's AWS bucket and is linked in place. The [agent guide](AGENTS.md) explains how to query it.

## Collections

@COLLECTIONS@

@COUNT_CLAIM@

The groups have their own READMEs: [Open SkySat](https://source.coop/portolan-mirrors/planet-open-samples/open-skysat/README.md), [Planet University](https://source.coop/portolan-mirrors/planet-open-samples/planet-university/README.md), [Open Canada](https://source.coop/portolan-mirrors/planet-open-samples/open-canada/README.md) and [SpaceNet 7](https://source.coop/portolan-mirrors/planet-open-samples/spacenet-7/README.md). Fusion is one collection at the top level.

## Count the items per collection

The item index of every collection, read together with DuckDB. It returns one row per collection, with the counts in the table above:

```sql
SELECT collection, count(*) AS items
FROM read_parquet([
  @ITEM_INDEXES@
], union_by_name = true)
GROUP BY collection
ORDER BY items DESC;
```

## What is not mirrored

Planet's root lists more than these samples. The mirror leaves these out:

@EXCLUDED@

## License

The licence differs by sample, and each collection carries its own `license` and a `license` link. Most are [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/): Open Canada, SpaceNet 7, Planet Fusion and two of the Planet University exercises. Open SkySat and the Brandenburg exercise are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). All come from Planet's STAC, and each collection README quotes the attribution Planet asks for where it gives one. Planet Labs PBC holds the rights; SpaceNet LLC licenses the SpaceNet 7 dataset. Share-alike applies to anything adapted from a CC BY-SA collection.

## Provenance

Every catalog, collection and item here is rebuilt from Planet's [STAC](https://www.planet.com/data/stac/catalog.json) by the scripts in the [source repository](https://github.com/portolan-mirrors/planet-open-samples). Each collection links its upstream document (`canonical`) and Planet's STAC browser page (`via`), and each item links its upstream item. This is a mirror: the producer is Planet Labs PBC (and SpaceNet LLC for SpaceNet 7), and the host is Portolan Mirrors on Source Cooperative, contact nissim@radiant.earth.

### Changes from upstream

- Planet nests collections in collections (Open SkySat). Here each site is one collection, and its stereo capture items join it.
- Collections with 20 or more items group them in year, month and part subcatalogs.
- Asset hrefs are absolute HTTPS URLs. SpaceNet's `s3://spacenet-dataset/` hrefs become `https://spacenet-dataset.s3.amazonaws.com/`.
- Every asset has `file:size` and an MD5 `file:checksum` (multihash prefix `d50110`), from the host's own MD5 (`x-goog-hash` on Google Cloud Storage, the single-part ETag on S3).
- A GeoTIFF has the COG media type only if it passes rio-cogeo's validator. The GeoTIFFs that fail it (the SpaceNet 7 mosaics, the Fusion QA layers and a few others) have a lossless COG copy in this product, at `data/cog/`, as the data asset (DEFLATE, nearest-neighbour overviews for masks and quality layers, average for imagery); the original file stays beside it as the `<key>-source` asset with the `source` role.
- Items move to the projection extension v2.0.0 (`proj:epsg` becomes `proj:code`) and to the STAC 1.1 `bands` array (raster v1 `raster:bands` merged with `eo:bands` names), which the Portolan extension registry pins.
- Planet's San Francisco point cloud item (`san-francisco-3d-copc`) carries the SP Crater site's footprint, in Arizona. It takes the footprint of the San Francisco DSM item, made from the same stereo frames.
- One Panama Bloom scene's `udm2` asset points at the scene's metadata XML; it is dropped rather than typed as a GeoTIFF.
- The Brandenburg exercise is one scene with one file, so its COG is a collection asset and the collection has no items (a Portolan single-file collection).
- Each collection adds an item index (`items.parquet`, stac-geoparquet), footprint tiles (`footprints.pmtiles`), MapLibre styles and a thumbnail; each imagery collection adds an 8-bit overview (`overview.tif`, with `overview.pmtiles` tiles for the styles), drawn from the newest file at each place. The overview is a preview, not data: the collection README says which asset, bands and stretch it shows.
- Planet University items prefix every asset key with the item id; the prefix is dropped, so a key means the same product in every item.
- Assets whose files do not exist upstream are dropped: @DROPPED@.
- Planet's STAC names the SpaceNet 7 training labels `<image>.tif_Buildings.geojson`; the bucket holds `<image>_Buildings.geojson`, which the mirror links after checking the bucket listing.
- Item `via` links to Planet's Data API are dropped: the API needs a Planet account.

## How this mirror stays current

A weekly GitHub Actions job (`.github/workflows/sync.yml`) crawls Planet's STAC, lists the SpaceNet 7 prefix and sends a HEAD request for every asset. It compares digests of the STAC documents and of the file sizes and ETags with `sync/state.json`. When nothing changed it stops. Otherwise it rebuilds, converts any new non-COG GeoTIFFs, rebuilds the item indexes of the changed collections, publishes through the Portolan Mirrors OIDC role and commits the new state. A new sample in Planet's root is reported in an issue, never mirrored without a review. Each collection's `updated` is the time of the sync that last changed its items.
