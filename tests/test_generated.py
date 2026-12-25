#!/usr/bin/env python3
"""Checks on the generated catalog in build/catalog/, before it publishes.

- Every asset of every item has a title, a description, file:size and an
  MD5 file:checksum (multihash d50110), taken from the host (PTL-AST-003),
  or a SHA-256 one (1220) for a file this mirror hosts.
- No catalog or collection lists 20 or more items or collections directly
  (PORTO-CORE-078): the year, month and part subcatalogs keep it that way.
- Every collection with items has its item index and footprint tiles;
  every collection with an `overview` setting has an overview COG with the
  visual and overview roles and an interval (PTL-VIZ-007); every collection
  has a thumbnail and styles with exactly one default, and states a
  licence and an attribution.
- Every `match` label in a style is a value the collection's items have,
  and a colour-by style has at least two.
- Every collection and catalog has `updated` set, and the root's is the
  newest below it.

Run after tools/build.py, tools/overviews.py and tools/build_indexes.py:
    python3 tests/test_generated.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_indexes  # noqa: E402
import site_config as cfg  # noqa: E402

CAT = ROOT / "build" / "catalog"
SHA256 = re.compile(r"1220[0-9a-f]{64}")
MD5 = re.compile(r"d50110[0-9a-f]{32}")
FANOUT = 20


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def walk(path: Path, errors: list[str], items: list[dict] | None = None) -> list[dict]:
    """Every item under the catalog or collection at path, checking fan-out."""
    items = [] if items is None else items
    doc = load(path)
    flat = [x for x in doc["links"] if x["rel"] == "item"]
    children = [x for x in doc["links"] if x["rel"] == "child"]
    if len(flat) + len(children) >= FANOUT:
        errors.append(f"{path.relative_to(CAT)}: {len(flat) + len(children)} children")
    if not doc.get("updated"):
        errors.append(f"{path.relative_to(CAT)}: no `updated`")
    for x in flat:
        items.append(load(path.parent / x["href"]))
    for x in children:
        walk(path.parent / x["href"], errors, items)
    return items


def check_item_assets(items: list[dict]) -> list[str]:
    bad = []
    for it in items:
        for key, a in it["assets"].items():
            if not isinstance(a.get("file:size"), int) or a["file:size"] <= 0:
                bad.append(f"{it['id']} {key}: no file:size")
            ck = str(a.get("file:checksum", ""))
            if not (MD5.fullmatch(ck) or SHA256.fullmatch(ck)):
                bad.append(f"{it['id']} {key}: no MD5 or SHA-256 file:checksum ({ck[:12]})")
            if not a.get("description") or not a.get("title"):
                bad.append(f"{it['id']} {key}: no title or description")
    return bad


def match_labels(expr) -> list:
    if not (isinstance(expr, list) and expr and expr[0] == "match"):
        return []
    return expr[2:-1:2]


def check_collection(cid: str, cdir: Path, items: list[dict]) -> list[str]:
    coll = load(cdir / "collection.json")
    c = cfg.COLLECTIONS[cid]
    errors = []
    assets = coll["assets"]
    want = ["thumbnail"]
    if items:
        want.append("items")
    if c.get("overview"):
        want.append("overview")
    for key in want:
        if key not in assets:
            errors.append(f"{cid}: no `{key}` asset")
    if items and not any(x["rel"] == "pmtiles" and x["href"] == "./footprints.pmtiles"
                         for x in coll["links"]):
        errors.append(f"{cid}: no pmtiles link to its footprints")
    ov = assets.get("overview", {})
    if ov and not ({"visual", "overview"} <= set(ov.get("roles", []))
                   and ov.get("type") == cfg.COG_TYPE
                   and ov.get("start_datetime") and ov.get("end_datetime")):
        errors.append(f"{cid}: the overview lacks the COG type, roles or interval")
    styles = {k: a for k, a in assets.items() if "style" in a.get("roles", [])}
    defaults = [k for k, a in styles.items() if "default" in a["roles"]]
    if len(defaults) != 1:
        errors.append(f"{cid}: {len(defaults)} default styles")
    props = [build_indexes.tile_properties(it) for it in items]
    for key, a in styles.items():
        doc = load(cdir / a["href"])
        for layer in doc["layers"]:
            for paint in layer.get("paint", {}).values():
                labels = match_labels(paint)
                if not labels:
                    continue
                field = paint[1][1]
                have = {p[field] for p in props}
                extra = [v for v in labels if v not in have]
                if extra:
                    errors.append(f"{cid} {key}: legend lists {extra}, absent from the data")
                if len(labels) < 2:
                    errors.append(f"{cid} {key}: one category paints every item alike")
    for key, a in assets.items():
        if "://" not in a["href"] and not SHA256.fullmatch(str(a.get("file:checksum", ""))):
            errors.append(f"{cid}: asset {key} has no file:checksum")
        if not a.get("description"):
            errors.append(f"{cid}: asset {key} has no description")
    if not coll.get("license") or not coll.get("attribution"):
        errors.append(f"{cid}: no licence or attribution")
    if not any(x["rel"] == "license" for x in coll["links"]):
        errors.append(f"{cid}: no license link")
    return errors


def main() -> int:
    root = CAT / "catalog.json"
    if not root.exists():
        print("error  build/catalog/catalog.json is missing; run tools/build.py")
        return 1
    errors: list[str] = []
    all_items = walk(root, errors)
    errors += check_item_assets(all_items)
    newest = []
    for cid in cfg.COLLECTIONS:
        cdir = CAT / cfg.collection_path(cid)
        items = [it for it in all_items if it["collection"] == cid]
        if not items and not cfg.single_file(cid):
            errors.append(f"{cid}: no items")
        errors += check_collection(cid, cdir, items)
        newest.append(load(cdir / "collection.json").get("updated") or "")
    if newest and load(root).get("updated") != max(newest):
        errors.append("the root's `updated` is not the newest collection's")
    for e in errors[:50]:
        print(f"error  {e}")
    if len(errors) > 50:
        print(f"... and {len(errors) - 50} more")
    if errors:
        return 1
    print(f"OK: {len(all_items)} items, every asset sized, checksummed and described; "
          f"{len(cfg.COLLECTIONS)} collections with their indexes, overviews, "
          "thumbnails and styles")
    return 0


if __name__ == "__main__":
    sys.exit(main())
