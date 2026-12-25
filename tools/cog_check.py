#!/usr/bin/env python3
"""Keep sources/cogs.parquet: a COG check of every upstream GeoTIFF.

    python3 tools/cog_check.py                 # check what is new or changed
    python3 tools/cog_check.py --workers 16

Planet's STAC types most GeoTIFFs as cloud-optimized and some as plain
GeoTIFF. tools/build.py gives a GeoTIFF asset the COG media type only when
this table says rio-cogeo's validator passed it. One row per GeoTIFF href
in sources/assets.parquet (tools/fetch_upstream.py): href, ETag, whether it
is a valid COG, and the validator's first error. A row is reused while the
href and ETag match, so a sync checks only new and replaced files. The
validator reads the TIFF header with HTTP range requests, not the file.
"""
from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import site_config as cfg  # noqa: E402
from fetch_upstream import read_assets  # noqa: E402

TABLE = ROOT / "sources" / "cogs.parquet"


def read_table(path: Path | None = None) -> dict[str, dict]:
    path = path or TABLE
    if not path.exists():
        return {}
    import pyarrow.parquet as pq
    return {r["href"]: r for r in pq.read_table(path).to_pylist()}


def write_table(rows: list[dict], path: Path | None = None) -> None:
    path = path or TABLE
    import pyarrow as pa
    import pyarrow.parquet as pq
    rows = sorted(rows, key=lambda r: r["href"])
    table = pa.table({
        "href": pa.array([r["href"] for r in rows], pa.string()),
        "etag": pa.array([r["etag"] for r in rows], pa.string()),
        "is_cog": pa.array([r["is_cog"] for r in rows], pa.bool_()),
        "error": pa.array([r["error"] for r in rows], pa.string())})
    tmp = path.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(path)


def validate(href: str) -> tuple[bool, str | None] | None:
    """(is_cog, first error), or None when the file could not be read."""
    from rio_cogeo.cogeo import cog_validate
    try:
        ok, errors, _warnings = cog_validate(href, quiet=True)
    except Exception:  # noqa: BLE001 - unreadable: checked again next run
        return None
    return bool(ok), (errors[0][:500] if errors else None)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()
    # Header reads only; the hosts are public, so never sign a request.
    os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    os.environ["AWS_NO_SIGN_REQUEST"] = "YES"
    for var in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        os.environ.pop(var, None)
    assets = read_assets()
    if not assets:
        sys.exit("sources/assets.parquet is missing; run tools/fetch_upstream.py")
    tifs = [r for r in assets.values() if r["status"] == 200 and cfg.is_geotiff(r["href"])]
    old = read_table()
    done = [old[r["href"]] for r in tifs
            if r["href"] in old and old[r["href"]]["etag"] == r["etag"]]
    todo = [r for r in tifs
            if not (r["href"] in old and old[r["href"]]["etag"] == r["etag"])]
    print(f"{len(tifs)} GeoTIFFs; {len(done)} checked before; {len(todo)} to check",
          flush=True)

    def work(r: dict) -> dict | None:
        res = validate(r["href"])
        if res is None:
            return None
        return {"href": r["href"], "etag": r["etag"], "is_cog": res[0], "error": res[1]}

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(work, todo))
    new = [row for row in results if row is not None]
    unreadable = len(results) - len(new)
    rows = done + new
    if new or len(old) != len(rows):
        write_table(rows)
    bad = [r for r in rows if not r["is_cog"]]
    print(f"{len(rows) - len(bad)} valid COGs, {len(bad)} not, {unreadable} unreadable",
          flush=True)
    for r in bad[:5]:
        print(f"  not a COG: {r['href']}: {r['error']}")
    return 1 if unreadable else 0


if __name__ == "__main__":
    raise SystemExit(main())
