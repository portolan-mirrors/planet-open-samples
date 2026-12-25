#!/usr/bin/env python3
"""Fetch Planet's open STAC and measure every file it links to.

    python3 tools/fetch_upstream.py            # crawl, list, HEAD; write sources/
    python3 tools/fetch_upstream.py --workers 16

Writes, all under sources/ (gitignored):

- upstream/<path>: every catalog, collection and item JSON below
  https://www.planet.com/data/stac/catalog.json, at its path under that URL,
  except the children named in site_config.EXCLUDED, which are never read;
- sn7_listing.json: an anonymous listing of the SpaceNet 7 prefix of the
  public `spacenet-dataset` bucket (about 9,200 objects, 10 LIST requests),
  which gives size and ETag for every SpaceNet asset and the real keys of
  the training labels (README.md, "Changes from upstream");
- assets.parquet: one row per asset href: HTTP status, size, MD5, ETag and
  Last-Modified. Google Cloud Storage answers a HEAD with the object's MD5
  in `x-goog-hash`; a single-part S3 ETag is the MD5. The MD5 becomes the
  asset's `file:checksum` (multihash prefix d50110);
- digest.json: a sha256 over the STAC documents and one over the asset rows.
  tools/sync.py compares them with sync/state.json;
- cogs.parquet and converted.parquet: the published copies (under
  `_sources/`) of the COG check and conversion tables, when no local copy
  exists, so a fresh runner checks and converts only new or replaced files;
- new_children.json: children of Planet's root that this mirror neither
  mirrors nor excludes. They are never mirrored without a review of their
  licence; the sync opens an issue naming them.

Reads only. Anonymous HTTPS throughout: no credentials, no requester-pays
request. Needs pyarrow.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urljoin

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import site_config as cfg  # noqa: E402

SOURCES = ROOT / "sources"
UPSTREAM = SOURCES / "upstream"
SN7_LISTING = SOURCES / "sn7_listing.json"
ASSETS = SOURCES / "assets.parquet"
DIGEST = SOURCES / "digest.json"
FETCHED = SOURCES / "fetched_at.txt"
NEW_CHILDREN = SOURCES / "new_children.json"
UA = {"User-Agent": "portolan-mirror-sync (+https://github.com/portolan-mirrors/planet-open-samples)"}
SAFE_PATH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./ -]{0,300}\.json")
SN7_HTTPS = "https://spacenet-dataset.s3.amazonaws.com/"
SAFE_URL = re.compile(r"https://[A-Za-z0-9.-]+/[A-Za-z0-9_./~%-]{0,300}")


def get(url: str, method: str = "GET", tries: int = 5):
    """(status, headers, body) of an anonymous request, retried on network
    errors and 5xx. A 403 or 404 is an answer, not an error."""
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, method=method, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, resp.headers, resp.read() if method == "GET" else b""
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404, 410):
                return exc.code, exc.headers, b""
            last = exc
        except OSError as exc:
            last = exc
        time.sleep(2 ** attempt)
    raise SystemExit(f"fetch failed: {method} {url}: {last}")


def rel_path(url: str) -> str:
    if not url.startswith(cfg.UPSTREAM_STAC):
        raise SystemExit(f"fetch failed: {url} is outside {cfg.UPSTREAM_STAC}")
    path = url[len(cfg.UPSTREAM_STAC):]
    if not SAFE_PATH.fullmatch(path) or ".." in path.split("/"):
        raise SystemExit(f"fetch failed: unexpected STAC path {path!r}")
    return path


def known_tops() -> set[str]:
    """The top directories under Planet's root that this mirror maps."""
    return {s.split("/")[0] for c in cfg.COLLECTIONS.values() for s in c["sources"]}


def crawl(workers: int, get=get) -> tuple[dict[str, bytes], list[str]]:
    """Every STAC document under the root, by path, and the root children
    this mirror neither maps nor excludes. Follows child and item links
    only, never into an excluded child, and never into a new child of the
    root: its documents and files are not read until a maintainer reviews
    its licence and adds it to tools/site_config.py."""
    docs: dict[str, bytes] = {}
    new_children: list[str] = []
    known = known_tops()
    frontier = [cfg.UPSTREAM_ROOT]
    with ThreadPoolExecutor(workers) as pool:
        while frontier:
            todo = [u for u in dict.fromkeys(frontier) if rel_path(u) not in docs
                    and rel_path(u) not in cfg.EXCLUDED]
            frontier = []
            for url, (status, _h, body) in zip(todo, pool.map(get, todo)):
                if status != 200:
                    raise SystemExit(f"fetch failed: {url} answered {status}")
                path = rel_path(url)
                docs[path] = body
                doc = json.loads(body)
                for link in doc.get("links", []):
                    if link.get("rel") not in ("child", "item"):
                        continue
                    child = urljoin(url, link["href"])
                    if path == "catalog.json":
                        if not child.startswith(cfg.UPSTREAM_STAC):
                            # A sample hosted elsewhere is never crawled: it is
                            # reported until a maintainer excludes it. The URL
                            # goes into a workflow output and an issue, so an
                            # odd one is refused rather than passed on.
                            if not SAFE_URL.fullmatch(child):
                                raise SystemExit(f"fetch failed: unexpected root child {child!r}")
                            if child not in cfg.EXCLUDED:
                                print(f"notice: Planet's root links {child}", flush=True)
                                new_children.append(child)
                            continue
                        cpath = rel_path(child)
                        if cpath not in cfg.EXCLUDED and cpath.split("/")[0] not in known:
                            print(f"notice: Planet's root lists a new child {cpath}", flush=True)
                            new_children.append(cpath)
                            continue
                    frontier.append(child)
            print(f"{len(docs)} STAC documents", flush=True)
    return docs, sorted(set(new_children))


def list_sn7() -> list[dict]:
    """Anonymous ListObjectsV2 over the SpaceNet 7 prefix."""
    rows, token = [], None
    ns = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
    while True:
        url = f"{SN7_HTTPS}?list-type=2&prefix={quote(cfg.SN7_PREFIX)}"
        if token:
            url += f"&continuation-token={quote(token)}"
        status, _h, body = get(url)
        if status != 200:
            raise SystemExit(f"fetch failed: listing {cfg.SN7_BUCKET} answered {status}")
        tree = ET.fromstring(body)
        for c in tree.findall("s:Contents", ns):
            rows.append({"key": c.findtext("s:Key", namespaces=ns),
                         "size": int(c.findtext("s:Size", namespaces=ns)),
                         "etag": c.findtext("s:ETag", namespaces=ns).strip('"'),
                         "last_modified": c.findtext("s:LastModified", namespaces=ns)})
        if tree.findtext("s:IsTruncated", namespaces=ns) != "true":
            return rows
        token = tree.findtext("s:NextContinuationToken", namespaces=ns)


def asset_hrefs(docs: dict[str, bytes]) -> list[str]:
    out = set()
    for body in docs.values():
        doc = json.loads(body)
        for a in doc.get("assets", {}).values():
            if isinstance(a.get("href"), str):
                out.add(cfg.http_href(urljoin(cfg.UPSTREAM_STAC, a["href"])))
    return sorted(out)


def head_row(href: str) -> dict:
    status, h, _ = get(href, method="HEAD")
    row = {"href": href, "status": status, "size": None, "md5": None,
           "etag": None, "last_modified": None, "content_type": None}
    if status != 200:
        return row
    md5 = None
    for v in h.get_all("x-goog-hash") or []:
        if v.startswith("md5="):
            md5 = base64.b64decode(v[4:]).hex()
    etag = (h.get("ETag") or "").strip('"')
    if md5 is None and re.fullmatch(r"[0-9a-f]{32}", etag):
        md5 = etag
    row.update(size=int(h["Content-Length"]) if h.get("Content-Length") else None,
               md5=md5, etag=etag, last_modified=h.get("Last-Modified"),
               content_type=h.get("Content-Type"))
    return row


def sn7_row(href: str, listing: dict[str, dict]) -> dict:
    key = href[len(SN7_HTTPS):]
    obj = listing.get(key)
    row = {"href": href, "status": 404, "size": None, "md5": None, "etag": None,
           "last_modified": None, "content_type": None}
    if obj:
        etag = obj["etag"]
        row.update(status=200, size=obj["size"], etag=etag,
                   md5=etag if re.fullmatch(r"[0-9a-f]{32}", etag) else None,
                   last_modified=obj["last_modified"])
    return row


def write_assets(rows: list[dict]) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq
    rows = sorted(rows, key=lambda r: r["href"])
    cols = {"href": pa.string(), "status": pa.int32(), "size": pa.int64(),
            "md5": pa.string(), "etag": pa.string(), "last_modified": pa.string(),
            "content_type": pa.string()}
    table = pa.table({c: pa.array([r[c] for r in rows], t) for c, t in cols.items()})
    tmp = ASSETS.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(ASSETS)


def read_assets() -> dict[str, dict]:
    if not ASSETS.exists():
        return {}
    import pyarrow.parquet as pq
    return {r["href"]: r for r in pq.read_table(ASSETS).to_pylist()}


def digest_docs(docs: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for path in sorted(docs):
        h.update(path.encode() + b"\0" + hashlib.sha256(docs[path]).digest())
    return h.hexdigest()


def digest_assets(rows: list[dict]) -> str:
    lines = sorted(f"{r['href']}\t{r['status']}\t{r['size']}\t{r['etag']}" for r in rows)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


PUBLISHED_TABLES = ("cogs.parquet", "converted.parquet")


def fetch_table(name: str) -> None:
    """The published copy of a table, unless a local one exists. Only a 404
    means there is none yet; any other failure stops the run, so an outage
    cannot start a full COG check and conversion of every file."""
    path = SOURCES / name
    if path.exists():
        return
    status, _, body = get(f"{cfg.PUBLIC_BASE}/_sources/{name}")
    if status == 404:
        print(f"no published {name} yet", flush=True)
        return
    if status != 200:
        raise SystemExit(f"published {name}: HTTP {status}")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(body)
    tmp.replace(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()
    fetched = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    docs, new_children = crawl(args.workers)
    listing = list_sn7()
    print(f"{len(listing)} SpaceNet 7 objects listed", flush=True)
    by_key = {r["key"]: r for r in listing}
    hrefs = asset_hrefs(docs)
    sn7 = [h for h in hrefs if h.startswith(SN7_HTTPS)]
    others = [h for h in hrefs if not h.startswith(SN7_HTTPS)]
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(head_row, others))
    rows += [sn7_row(h, by_key) for h in sn7]
    print(f"{len(rows)} asset hrefs; {sum(r['status'] != 200 for r in rows)} not found",
          flush=True)

    # Write only after every request succeeded, so a failed run leaves the
    # previous sources whole.
    if UPSTREAM.exists():
        import shutil
        shutil.rmtree(UPSTREAM)
    for path, body in docs.items():
        out = UPSTREAM / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
    SN7_LISTING.write_text(json.dumps(listing, indent=0) + "\n")
    write_assets(rows)
    DIGEST.write_text(json.dumps({"stac": digest_docs(docs),
                                  "assets": digest_assets(rows),
                                  "sn7_listing": digest_assets(
                                      [{"href": r["key"], "status": 200, "size": r["size"],
                                        "etag": r["etag"]} for r in listing]),
                                  "documents": len(docs)}, indent=2) + "\n")
    FETCHED.write_text(fetched + "\n")
    NEW_CHILDREN.write_text(json.dumps(sorted(new_children)) + "\n")
    for name in PUBLISHED_TABLES:
        fetch_table(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
