#!/usr/bin/env bash
# Trim the Pexels source (git-ignored) to 10-34 s: clip.mp4 (720p H.264, no audio) + 1 fps frames (640 px).
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)/backend/data/clip"
ffmpeg -y -v error -ss 10 -to 34 -i "$DIR/source.mp4" -vf scale=-2:720 -c:v libx264 -crf 26 -preset slow \
  -pix_fmt yuv420p -an -movflags +faststart "$DIR/clip.mp4"
size=$(wc -c < "$DIR/clip.mp4")
[ "$size" -lt 8000000 ] || { echo "clip.mp4 is $size bytes (>= 8 MB)" >&2; exit 1; }
mkdir -p "$DIR/frames" && rm -f "$DIR"/frames/*.jpg
ffmpeg -y -v error -i "$DIR/clip.mp4" -vf fps=1,scale=640:-2 -q:v 4 "$DIR/frames/%03d.jpg"
echo "clip.mp4 $size bytes, $(ls "$DIR/frames" | wc -l | tr -d ' ') frames"
