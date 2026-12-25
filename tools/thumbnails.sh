#!/usr/bin/env bash
# Render each collection's thumbnail from its default style and copy it to
# catalog/<path>/thumbnail.png, which git tracks.
#
#   tools/thumbnails.sh [collection ...]
#
# Run after tools/build.py, tools/overviews.py and tools/build_indexes.py:
# the render reads the default style and the PMTiles in build/catalog/.
# Needs a running chiitiler on $PORT (default 13643) and the
# portolan-thumbnails skill at $SKILL, whose frame.py gives the 3:2 card
# frame. The skill's own render_one.sh points every style source at one
# archive, and the overview styles have two, so tools/thumb_style.py
# writes the styles instead; the blank-probe gate is the skill's. A
# collection with no tracked thumbnail yet gets an empty placeholder and a
# rebuild first, so its collection.json declares the asset. Every image
# must still be looked at before it is committed. Re-run tools/build.py
# and tools/build_indexes.py after, so the checksums match the new bytes.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKILL="${SKILL:-$HOME/.claude/plugins/cache/portolan-skills/portolan/0.6.0/skills/portolan-thumbnails}"
PY="${PY:-$ROOT/.venv/bin/python}"
PORT="${PORT:-13643}"
WORK="${WORK:-$ROOT/build/thumbs}"
mkdir -p "$WORK"
: "${BASEMAP_URL:=}"
if [ -z "$BASEMAP_URL" ]; then
  BASEMAP_URL=$(bash "$SKILL/scripts/pick_basemap.sh")
fi
echo "basemap: $BASEMAP_URL"

if [ "$#" -gt 0 ]; then
  ids="$*"
else
  ids=$("$PY" -c "
import sys; sys.path.insert(0, '$ROOT/tools')
import site_config as cfg
print(' '.join(cfg.COLLECTIONS))")
fi
path_of() {
  "$PY" -c "import sys; sys.path.insert(0, '$ROOT/tools'); import site_config as cfg; print(cfg.collection_path('$1'))"
}

placeholder=false
for cid in $ids; do
  rel=$(path_of "$cid")
  if [ ! -s "$ROOT/catalog/$rel/thumbnail.png" ]; then
    mkdir -p "$ROOT/catalog/$rel"
    : > "$ROOT/catalog/$rel/thumbnail.png"
    placeholder=true
  fi
done
if [ "$placeholder" = true ]; then
  "$PY" "$ROOT/tools/build.py"
  "$PY" "$ROOT/tools/build_indexes.py"
fi

render() {  # style-file bbox size outfile
  curl -s -X POST "http://localhost:$PORT/clip.png?bbox=$2&size=$3" \
    -H "Content-Type: application/json" -d "{\"style\": $(cat "$1")}" \
    -o "$4" -w "%{http_code}"
}

for cid in $ids; do
  rel=$(path_of "$cid")
  dir="$ROOT/build/catalog/$rel"
  bbox=$("$PY" "$ROOT/tools/thumb_style.py" "$dir" "$BASEMAP_URL" "$WORK")
  frame=$(python3 "$SKILL/scripts/frame.py" --bbox "$bbox" --size 1024 \
    | python3 -c "import json,sys; print(json.load(sys.stdin)['bbox'])")
  # frame.py clamps a world-wide extent to the world width and loses the
  # 3:2 card shape; tools/thumb_frame.py restores it.
  frame=$(python3 "$ROOT/tools/thumb_frame.py" "$bbox" "$frame")
  out="$ROOT/catalog/$rel/thumbnail.png"
  code=$(render "$WORK/render-style.json" "$frame" 1024 "$WORK/$cid.png")
  render "$WORK/probe-style.json" "$frame" 256 "$WORK/probe.png" > /dev/null
  render "$WORK/blank-style.json" "$frame" 256 "$WORK/blank.png" > /dev/null
  if [ "$code" != "200" ]; then
    echo "$cid FAIL http=$code"; continue
  fi
  if cmp -s "$WORK/probe.png" "$WORK/blank.png"; then
    echo "$cid FAIL-empty: the style drew nothing"; continue
  fi
  cp "$WORK/$cid.png" "$out"
  echo "$cid ok frame=$frame bytes=$(stat -c%s "$out")"
done
