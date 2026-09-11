#!/usr/bin/env bash
# Rebuilds the media toolchain in a fresh Claude session.
# Containers are wiped between sessions; this restores everything in one command.
#   bash media-toolkit/setup.sh
set -euo pipefail

echo "[1/2] system packages (ffmpeg, ImageMagick, exiftool, HEIC)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq 2>/dev/null || true
apt-get install -y -qq --no-install-recommends \
  ffmpeg imagemagick libimage-exiftool-perl libheif1 libheif-examples

echo "[2/2] python imaging stack"
pip install --quiet pillow pillow-heif numpy opencv-python-headless

echo
for b in ffmpeg ffprobe convert exiftool heif-convert; do
  printf "  %-14s %s\n" "$b" "$(command -v "$b" >/dev/null && echo OK || echo MISSING)"
done
python3 - <<'PY'
import importlib
for m in ("PIL", "numpy", "cv2", "pillow_heif"):
    try:
        mod = importlib.import_module(m)
        print("  %-14s OK %s" % (m, getattr(mod, "__version__", "")))
    except Exception:
        print("  %-14s MISSING" % m)
PY
echo
echo "Ready. Run: python3 media-toolkit/mediakit.py --help"
