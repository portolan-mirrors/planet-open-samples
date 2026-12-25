#!/usr/bin/env python3
"""Offline checks of tools/sync.py's state update.

Covers: an unchanged build leaves the state as it was; a changed
collection or table means publish; moved upstream digests with nothing to
publish still record the new digests, so the next probe stops early; and
the probe compares all three digests fetch_upstream writes.

Run: python3 tests/test_sync.py
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import sync  # noqa: E402

errors: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        errors.append(msg)


D = {"stac": "s", "assets": "a", "sn7_listing": "l"}
ch = {"spot": {"items_digest": "x", "changed": False, "updated": "u0",
               "source_updated": "s0", "items": 3}}
state = {"upstream": D, "tables": {"t": "1"},
         "collections": {"spot": {"items_digest": "x", "updated": "u0",
                                  "source_updated": "s0", "items": 3}}}
s = copy.deepcopy(state)
check(sync.apply_changes(s, ch, dict(D), {"t": "1"}) == (False, False) and s == state,
      "nothing changed: no publish, no new state")

E = dict(D, assets="b")
s = copy.deepcopy(state)
check(sync.apply_changes(s, ch, E, {"t": "1"}) == (False, True)
      and s["upstream"] == E, "a moved digest alone records the digest")

s = copy.deepcopy(state)
check(sync.apply_changes(s, ch, E, {"t": "2"}) == (True, True)
      and s["tables"] == {"t": "2"}, "a new table publishes")

ch2 = {"spot": dict(ch["spot"], items_digest="y", changed=True, updated="u1", items=4),
       "scan": {"items_digest": "z", "changed": True, "updated": "u1",
                "source_updated": None, "items": 1}}
s = copy.deepcopy(state)
check(sync.apply_changes(s, ch2, E, {"t": "1"}) == (True, True), "changed items publish")
check(s["collections"]["spot"] == {"items_digest": "y", "updated": "u1",
                                   "source_updated": "s0", "items": 4}, "the state follows the build")
check("scan" in s["collections"], "a new collection is recorded")

with tempfile.TemporaryDirectory() as t:
    p = Path(t) / "digest.json"
    p.write_text(json.dumps(dict(D, documents=5)))
    sync.DIGEST = p
    check(sync.upstream_digest() == D, "the probe compares the three digests and nothing else")

for e in errors:
    print(f"error  {e}")
if errors:
    raise SystemExit(1)
print("OK: the sync detects changes and records state as documented")
