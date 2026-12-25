#!/usr/bin/env python3
"""Offline check of tools/fetch_upstream.py's crawl.

A child of Planet's root that the mirror neither maps nor excludes is
reported and not crawled, so none of its documents or files reach the COG
check, the conversion or the build. An excluded child is not read at all,
and a mapped child is followed down to its items.

Run: python3 tests/test_fetch.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import fetch_upstream  # noqa: E402
import site_config as cfg  # noqa: E402

errors: list[str] = []
known = sorted(fetch_upstream.known_tops())[0]
excluded = sorted(cfg.EXCLUDED)[0]
base = cfg.UPSTREAM_STAC
served = {
    "catalog.json": {"links": [
        {"rel": "child", "href": f"./{known}/catalog.json"},
        {"rel": "child", "href": f"./{excluded}"},
        {"rel": "child", "href": "./brand-new/catalog.json"},
        {"rel": "child", "href": "https://elsewhere.example.org/catalog.json"}]},
    f"{known}/catalog.json": {"links": [{"rel": "item", "href": "./a.json"}]},
    f"{known}/a.json": {"type": "Feature", "links": []},
    "brand-new/catalog.json": {"links": [{"rel": "item", "href": "./b.json"}]},
}
asked = []


def get(url):
    asked.append(url)
    path = url[len(base):]
    if path in served:
        return 200, {}, json.dumps(served[path]).encode()
    return 404, {}, b""


docs, new = fetch_upstream.crawl(2, get=get)
if new != ["brand-new/catalog.json", "https://elsewhere.example.org/catalog.json"]:
    errors.append(f"the new child is reported: {new}")
if any("brand-new" in u or "elsewhere" in u for u in asked):
    errors.append("the new child was crawled")
if any(excluded in u for u in asked):
    errors.append("the excluded child was read")
if f"{known}/a.json" not in docs:
    errors.append(f"a mapped child is followed to its items: {sorted(docs)}")
# Once a maintainer excludes the external child, it is neither reported
# nor requested.
ext = "https://elsewhere.example.org/catalog.json"
cfg.EXCLUDED[ext] = ("Elsewhere", "Reviewed and excluded.")
asked.clear()
try:
    docs, new = fetch_upstream.crawl(2, get=get)
finally:
    del cfg.EXCLUDED[ext]
if new != ["brand-new/catalog.json"] or any("elsewhere" in u for u in asked):
    errors.append(f"an excluded external child is still reported or read: {new}")

for e in errors:
    print(f"error  {e}")
if errors:
    raise SystemExit(1)
print("OK: the crawl skips new and excluded children and follows mapped ones")
