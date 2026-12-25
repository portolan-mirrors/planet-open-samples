#!/usr/bin/env python3
"""Make COG copies of the upstream GeoTIFFs that fail the COG check.

    python3 tools/convert_cogs.py                # convert what is new or changed
    python3 tools/convert_cogs.py --workers 24

For every GeoTIFF that sources/cogs.parquet marks as not a COG, this
downloads the file (anonymous HTTPS), rewrites it with GDAL's COG driver
(DEFLATE with a predictor, which is lossless; overviews with nearest
resampling for masks and QA layers, average for imagery) and stages it
at staging/data/cog/<host>/<path>. tools/upload_data.py uploads the staging
tree to `data/cog/` in the bucket. sources/converted.parquet records each
copy: the upstream href and ETag it was made from, and the copy's URL, size
and MD5. A copy is remade only when the upstream ETag changes.

Pixels, georeferencing and nodata are copied unchanged; only the layout
changes. The sizes are small (the SpaceNet 7 mosaics are about 4 MB each;
the largest are Fusion QA layers of about 17 MB), so the uploads stay
inside the cost rules in README.md. Needs gdal_translate on PATH.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import site_config as cfg  # noqa: E402
from cog_check import read_table as read_cogs  # noqa: E402
from fetch_upstream import UA, read_assets  # noqa: E402

TABLE = ROOT / "sources" / "converted.parquet"
STAGING = ROOT / "staging" / "data" / "cog"
MASK_HINTS = ("udm", "qa", "_qf", "mask")


def read_table() -> dict[str, dict]:
    if not TABLE.exists():
        return {}
    import pyarrow.parquet as pq
    return {r["href"]: r for r in pq.read_table(TABLE).to_pylist()}


def write_table(rows: list[dict]) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq
    rows = sorted(rows, key=lambda r: r["href"])
    cols = {"href": pa.string(), "etag": pa.string(), "cog_href": pa.string(),
            "cog_size": pa.int64(), "cog_md5": pa.string()}
    table = pa.table({c: pa.array([r[c] for r in rows], t) for c, t in cols.items()})
    tmp = TABLE.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(TABLE)


def rel_key(href: str) -> str:
    """The path of a copy under data/cog/: the upstream host and path."""
    rest = href.split("://", 1)[1]
    if ".." in rest.split("/") or "?" in rest:
        raise SystemExit(f"unexpected href {href}")
    return rest


def convert(href: str, etag: str) -> dict:
    out = STAGING / rel_key(href)
    out.parent.mkdir(parents=True, exist_ok=True)
    resampling = "NEAREST" if any(h in href.lower() for h in MASK_HINTS) else "AVERAGE"
    with tempfile.TemporaryDirectory(dir=STAGING.parent) as tmp:
        src = Path(tmp) / "in.tif"
        req = urllib.request.Request(href, headers=UA)
        with urllib.request.urlopen(req, timeout=300) as resp, src.open("wb") as fh:
            got = resp.headers.get("ETag", "").strip('"')
            while chunk := resp.read(1 << 20):
                fh.write(chunk)
        if got and got != etag:
            raise RuntimeError(f"{href} changed since the listing")
        dst = Path(tmp) / "out.tif"
        subprocess.run(["gdal_translate", "-q", "-of", "COG",
                        "-co", "COMPRESS=DEFLATE", "-co", "PREDICTOR=YES",
                        "-co", "BIGTIFF=IF_SAFER", "-co", f"RESAMPLING={resampling}",
                        "-co", "NUM_THREADS=1", str(src), str(dst)],
                       check=True, env={**os.environ, "GDAL_PAM_ENABLED": "NO"})
        dst.replace(out)
    data = out.read_bytes()
    return {"href": href, "etag": etag, "cog_href": cfg.COG_COPIES + rel_key(href),
            "cog_size": len(data), "cog_md5": hashlib.md5(data).hexdigest()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()
    assets = read_assets()
    cogs = read_cogs()
    old = read_table()
    want = [r for r in cogs.values()
            if not r["is_cog"] and assets.get(r["href"], {}).get("etag") == r["etag"]]
    # A row stands while the upstream file keeps its ETag, even when the
    # staging copy is absent (a fresh checkout or a CI runner): the copy is
    # already published, and the row records its size and MD5.
    keep = [old[r["href"]] for r in want
            if r["href"] in old and old[r["href"]]["etag"] == r["etag"]]
    kept = {r["href"] for r in keep}
    todo = [r for r in want if r["href"] not in kept]
    print(f"{len(want)} GeoTIFFs need a COG copy; {len(keep)} made before; "
          f"{len(todo)} to convert", flush=True)
    STAGING.mkdir(parents=True, exist_ok=True)

    def work(r):
        try:
            return convert(r["href"], r["etag"])
        except Exception as exc:  # noqa: BLE001 - reported, retried next run
            print(f"  failed: {r['href']}: {exc}", flush=True)
            return None

    with ThreadPoolExecutor(args.workers) as pool:
        new = [x for x in pool.map(work, todo) if x is not None]
    write_table(keep + new)
    failed = len(todo) - len(new)
    print(f"{len(new)} converted, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
