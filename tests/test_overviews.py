#!/usr/bin/env python3
"""Offline checks of tools/overviews.py.

Covers: the newest item at each footprint is drawn and the others are not;
items without the overview asset are skipped; the colour ramps run from
their first to their last anchor; the digest changes when a drawn file's
checksum changes and not when an undrawn item changes.

Run: python3 tests/test_overviews.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import numpy as np  # noqa: E402

import overviews  # noqa: E402
import site_config as cfg  # noqa: E402

errors: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        errors.append(msg)


def item(iid, t, bbox, key="sr", ck="a"):
    return {"id": iid, "bbox": bbox, "properties": {"datetime": t},
            "assets": {key: {"href": f"https://x/{iid}.tif", "file:checksum": ck}}}


A, B = [0, 0, 1, 1], [10, 10, 11, 11]
items = [item("a1", "2020-01-01T00:00:00Z", A), item("a2", "2021-01-01T00:00:00Z", A),
         item("b1", "2019-01-01T00:00:00Z", B), item("n", "2022-01-01T00:00:00Z", A, key="qa")]
chosen = [it["id"] for it in overviews.pick(items, "sr")]
check(chosen == ["b1", "a2"], f"newest per place, oldest first: {chosen}")

for name, anchors in overviews.RAMPS.items():
    rgb = overviews.ramp(np.array([0.0, 1.0]), name)
    check(tuple(rgb[0]) == anchors[0][1] and tuple(rgb[1]) == anchors[-1][1],
          f"{name} ramp ends at its anchors")

cid = next(c for c, v in cfg.COLLECTIONS.items() if v.get("overview") == "sr")
d = overviews.digest(cid, items)
moved = [dict(it) for it in items]
moved[1] = item("a2", "2021-01-01T00:00:00Z", A, ck="b")
check(overviews.digest(cid, moved) != d, "a drawn file's new checksum changes the digest")
other = [dict(it) for it in items]
other[0] = item("a1", "2020-01-01T00:00:00Z", A, ck="z")
check(overviews.digest(cid, other) == d, "an item that is not drawn leaves the digest")

for e in errors:
    print(f"error  {e}")
if errors:
    raise SystemExit(1)
print("OK: the overview picks, ramps and digests behave as documented")
