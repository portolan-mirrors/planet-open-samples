# AGENTS.md

## This Repository

The git-backed Portolan mirror of the openly licensed samples in Planet's
STAC catalog (`https://www.planet.com/data/stac/catalog.json`,
portolan-data issue 170). It publishes to
`s3://portolan-mirrors/planet-open-samples` and is served at
`https://data.source.coop/portolan-mirrors/planet-open-samples/`. Contact:
nissim@radiant.earth.

### The publish boundary

`build/catalog/` is the published catalog (`publish_dir` in
`catalog.publish.yaml`). `tools/build.py` writes it: a copy of `catalog/`
plus the generated items, collections, subcatalogs and READMEs. Everything
in `build/catalog/` is published and nothing outside it ever is, except the
COG copies in `staging/data/`, which `tools/upload_data.py` uploads under
`data/cog/`. Do not add a path outside `publish_dir` to `tools/publish.py`.

`catalog/` holds what people write by hand: the root `catalog.json`,
`README.md` and `AGENTS.md` (with `@...@` placeholders that
`tools/docs.py` fills), the icon, and the collection thumbnails. Every
other published file is generated. Edit `tools/site_config.py` and
`tools/docs.py`, never a file in `build/`.

### Generated files stay out of git

The item JSON, the collection and subcatalog JSON, the generated READMEs
and agent guides, `items.parquet`, `footprints.pmtiles`, the overviews,
the styles and the source tables (`assets.parquet`, `cogs.parquet`,
`converted.parquet`) are generated and gitignored. The thumbnails and the
icon are the exception: they are committed, because a render needs
chiitiler and a person must look at each image.

### Licences decide what is mirrored

A child of Planet's root is mirrored only when its licence is open and
unambiguous, and each collection states its own licence and attribution
(`tools/site_config.py`). A non-commercial or unclear sample goes in
`EXCLUDED` with the reason, and the root README lists it. Never add a
sample without reading its licence at the source.

### Link in place

Planet's and SpaceNet's files stay on their hosts; never copy them. Only a
GeoTIFF that fails `tools/cog_check.py` is converted, and its COG copy
becomes the data asset with the original kept as a `source` asset.

### Publishing

Two paths publish, and both use `tools/publish.py` and
`tools/upload_data.py`, never `portolan push`. The weekly `sync.yml`
workflow republishes what changed upstream, with the org OIDC role
(`README.md`, "How this mirror stays current"). A change to the build, the
docs or the thumbnails is published by hand after it merges to `main`,
through the `source-coop-proxy` AWS profile (`README.md`). Never export
`source-coop creds` into the shell. Publishing never deletes. Remove a
stale object from the bucket by hand.

`sync/state.json` is written only by `tools/sync.py`. Do not edit it by
hand: its digests decide which collections keep their `updated` date.

### The conformance allow-list

`ACCEPTED` in `tests/test_conformance.py` is empty. Never add an entry
without a matching row in `docs/conformance.md` giving the rule, where it
fires, why it is accepted, and the issue tracking its removal.

### Published agent guides

Every claim in a published `AGENTS.md` or README is quoted from Planet,
SpaceNet or the upstream STAC, measured from the files, or computed from
the items at build time, with a claim check beside it where it can go
stale. Do not write a count by hand. Put it in `tools/docs.py`, which
computes it.
