#!/usr/bin/env python3
"""Turn a collection's default style into one chiitiler can render locally.

    python3 tools/thumb_style.py COLLECTION_DIR BASEMAP_URL OUT_DIR

The published styles read `pmtiles://<public base>/...` archives. The render
reads the same archives from build/catalog/ instead, as tile templates with
the zoom range from each archive's header, so MapLibre overzooms the
deepest tile rather than asking for one that does not exist. A basemap at
reduced opacity goes underneath, on white. Writes render-style.json (all of
it), probe-style.json (no basemap) and blank-style.json (white only) to
OUT_DIR, for the portolan-thumbnails gate, and prints the collection bbox.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import site_config as cfg  # noqa: E402

OPACITY = 0.55


def zooms(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:127]
    return head[100], head[101]


def main() -> int:
    cdir, basemap, out = Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3])
    coll = json.loads((cdir / "collection.json").read_text())
    style_key = next(k for k, a in coll["assets"].items() if "default" in a.get("roles", [])
                     and "style" in a.get("roles", []))
    style = json.loads((cdir / coll["assets"][style_key]["href"]).read_text())
    prefix = f"pmtiles://{cfg.PUBLIC_BASE}/"
    sources = {}
    for name, src in style["sources"].items():
        url = src["url"]
        if not url.startswith(prefix):
            raise SystemExit(f"{name}: {url} is not under {prefix}")
        local = ROOT / "build" / "catalog" / url[len(prefix):]
        lo, hi = zooms(local)
        s = {"type": src["type"], "tiles": [f"pmtiles://{local}/{{z}}/{{x}}/{{y}}"],
             "minzoom": lo, "maxzoom": hi}
        if src["type"] == "raster":
            s["tileSize"] = src.get("tileSize", 256)
        sources[name] = s
    white = {"id": "background", "type": "background", "paint": {"background-color": "#ffffff"}}
    layers = [l for l in style["layers"] if l["type"] != "symbol"]
    render = {"version": 8, "sources": dict(sources, basemap={"type": "raster", "tiles": [basemap],
                                                                "tileSize": 256}),
              "layers": [white, {"id": "basemap", "type": "raster", "source": "basemap",
                                 "paint": {"raster-opacity": OPACITY}}] + layers}
    probe = {"version": 8, "sources": sources, "layers": [white] + layers}
    blank = {"version": 8, "sources": {}, "layers": [white]}
    out.mkdir(parents=True, exist_ok=True)
    for name, doc in (("render", render), ("probe", probe), ("blank", blank)):
        (out / f"{name}-style.json").write_text(json.dumps(doc))
    b = coll["extent"]["spatial"]["bbox"][0]
    print(",".join(str(v) for v in b))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
