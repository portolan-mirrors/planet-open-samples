#!/usr/bin/env python3
"""Keep the mirror current with Planet's STAC. Run by .github/workflows/sync.yml.

    python3 tools/sync.py probe              # did the STAC or a file change?
    python3 tools/sync.py prepare            # rebuild; write the new state
    python3 tools/sync.py prepare --dry-run  # rebuild and say what changed
    python3 tools/sync.py prepare --publish  # rebuild and republish regardless

**probe** runs tools/fetch_upstream.py, which reads every STAC document
under Planet's root (about 10,700 small JSON files), HEADs every linked
file outside SpaceNet's bucket, and lists the SpaceNet 7 prefix (10 LIST
requests). No data file is downloaded. It compares the three digests in
sources/digest.json (STAC documents; file status, size, MD5 and ETag;
SpaceNet listing) with `upstream` in sync/state.json. Equal means nothing
changed, and the run stops there.

**prepare** uses the sources the probe fetched (it fetches them when they
are missing) and runs, in order:

1. tools/cog_check.py: COG validation of new and replaced GeoTIFFs only
   (rows keyed by ETag, seeded from the published table);
2. tools/convert_cogs.py: COG copies of new or replaced GeoTIFFs that are
   not COGs, written to staging/ for tools/upload_data.py;
3. tools/build.py: the catalog. It hashes each collection's items and
   compares the hash with the state, so it knows which collections changed
   (build/sync-collections.json). An unchanged collection keeps its
   `updated` and rebuilds byte for byte, so nothing of it re-uploads;
4. tools/overviews.py, which redraws only overviews whose files changed and
   reuses the published ones, and tools/build_indexes.py.

Then it records the digests, the table digests and the changed
collections in sync/state.json.

Nothing here needs credentials. The workflow signs in after prepare and the
gates, uploads any new COG copies, publishes, and commits the state from a
separate job.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

STATE = ROOT / "sync" / "state.json"
DIGEST = ROOT / "sources" / "digest.json"
CHANGES = ROOT / "build" / "sync-collections.json"
BUILD_REPORT = ROOT / "build" / "build-report.json"
REPORT = ROOT / "build" / "sync-report.json"
TABLES = (ROOT / "sources" / "assets.parquet", ROOT / "sources" / "cogs.parquet",
          ROOT / "sources" / "converted.parquet")
DIGEST_KEYS = ("stac", "assets", "sn7_listing")


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"upstream": None, "tables": {}, "collections": {}}


def write_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def output(**values) -> None:
    """Report to the workflow (GITHUB_OUTPUT) and to the console."""
    path = os.environ.get("GITHUB_OUTPUT")
    for k, v in values.items():
        print(f"{k}={v}")
        if path:
            with open(path, "a") as fh:
                fh.write(f"{k}={v}\n")


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def upstream_digest() -> dict:
    d = json.loads(DIGEST.read_text())
    return {k: d[k] for k in DIGEST_KEYS}


def file_digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def new_children() -> list[str]:
    """Root children tools/fetch_upstream.py found and did not crawl."""
    path = ROOT / "sources" / "new_children.json"
    return json.loads(path.read_text()) if path.exists() else []


def probe(args) -> int:
    run([sys.executable, "tools/fetch_upstream.py"])
    state = load_state()
    now = upstream_digest()
    due = args.force or now != state.get("upstream")
    moved = [k for k in DIGEST_KEYS if now[k] != (state.get("upstream") or {}).get(k)]
    print(f"changed upstream: {', '.join(moved) or 'nothing'}")
    # Every probe reports the unreviewed root children, whether or not the
    # rest is due, so the notice repeats each week until a maintainer adds
    # the child to COLLECTIONS or EXCLUDED, and no failed or skipped
    # prepare can lose it.
    output(due=str(due).lower(), notices=",".join(new_children()))
    return 0


def apply_changes(state: dict, changes: dict, digest: dict,
                  tables: dict[str, str | None]) -> tuple[bool, bool]:
    """Fold a build's per-collection changes into the state, in place.

    Returns (publish, state_changed). A changed collection, or a changed
    asset, COG or conversion table (all three are published), means
    publish. Moved upstream digests with nothing to publish still change
    the state, so the next probe does not rebuild for them again."""
    publish = False
    for cid, ch in sorted(changes.items()):
        prev = state["collections"].get(cid, {})
        if ch["changed"] or prev.get("source_updated") != ch.get("source_updated"):
            state["collections"][cid] = {
                "items_digest": ch["items_digest"], "updated": ch["updated"],
                "items": ch["items"], "source_updated": ch.get("source_updated")}
            publish = True
    if tables != state.get("tables", {}):
        state["tables"] = tables
        publish = True
    state_changed = publish or state.get("upstream") != digest
    state["upstream"] = digest
    return publish, state_changed


def prepare(args) -> int:
    py = sys.executable
    if not DIGEST.exists():
        run([py, "tools/fetch_upstream.py"])
    digest = upstream_digest()
    notices = new_children()
    run([py, "tools/cog_check.py"])
    run([py, "tools/convert_cogs.py"])
    run([py, "tools/build.py"])
    changes = json.loads(CHANGES.read_text())
    built = json.loads(BUILD_REPORT.read_text())
    changed = sorted(c for c, v in changes.items() if v["changed"])
    report = {"changed": changed, "unchanged": sorted(set(changes) - set(changed)),
              "new_upstream_children": notices,
              "counts": built["counts"]}
    print(f"changed collections: {', '.join(changed) or 'none'}")
    # --publish is the recovery path: redraw every overview, so one from a
    # half-finished publish is never reused.
    run([py, "tools/overviews.py", *(["--force"] if args.publish else [])])
    run([py, "tools/build_indexes.py"])
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    if args.dry_run:
        output(changed="false", state_changed="false")
        return 0
    state = load_state()
    tables = {p.name: file_digest(p) for p in TABLES}
    publish, state_changed = apply_changes(state, changes, digest, tables)
    # --publish: republish even when nothing changed, to finish a publish
    # that failed part-way. tools/publish.py uploads only differing bytes.
    publish = publish or args.publish
    write_state(state)
    output(changed=str(publish).lower(), state_changed=str(state_changed).lower())
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe", help="fetch the STAC and compare it with the state")
    p.add_argument("--force", action="store_true", help="report due regardless")
    p.set_defaults(func=probe)
    p = sub.add_parser("prepare", help="rebuild and write the new state")
    p.add_argument("--dry-run", action="store_true",
                   help="rebuild and report the changed collections only")
    p.add_argument("--publish", action="store_true",
                   help="report changed=true, so the workflow republishes")
    p.set_defaults(func=prepare)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
