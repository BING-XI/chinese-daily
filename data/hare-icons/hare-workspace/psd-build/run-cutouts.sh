#!/usr/bin/env bash
# Run cutout.jsx over the lines of cut-job.tsv (source relative to hare-candidates, Minimum radius, grow,
# cut-out name), through the LinDobe launcher for Photoshop. The cut-outs land in /tmp/hare-psd/out:
# copy the ones to keep into ../cutouts (in hare-workspace). Sources are only read.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; cand="$(cd "$here/../../hare-candidates" && pwd)"
work=/tmp/hare-psd; mkdir -p "$work/out"
win() { printf 'Z:%s' "$(printf '%s' "$1" | sed 's|/|\\|g')"; }
: > "$work/cut-job.tsv"
while IFS=$'\t' read -r src min grow name; do
  [ -z "$src" ] && continue
  printf '%s\t%s\t%s\t%s\n' "$(win "$cand/$src")" "$min" "$grow" "$(win "$work/out/$name.png")" >> "$work/cut-job.tsv"
done < "$here/cut-job.tsv"
cp "$here/cutout.jsx" "$work/cutout.jsx"; echo 1 > "$work/quit"; rm -f "$work/ps-log-cut.txt" "$work"/out/*.png
"$HOME/.local/bin/adobewine" photoshop "$work/cutout.jsx" > /dev/null 2>&1
cat "$work/ps-log-cut.txt"; echo "cut-outs in $work/out"
