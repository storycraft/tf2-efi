#!/bin/bash
# Build our parts of the images from edk2-msm (Linux):
#   build_edk2.sh abl   boot menu and drivers -> build/SM6225_UEFI.fd
#   build_edk2.sh xbl   EDL prompt            -> build/EdlPrompt.efi
set -e
case "$1" in
  abl) FILE=FV/SM6225_UEFI.fd;;
  xbl) FILE=AARCH64/EdlPrompt.efi;;
  *) echo "usage: build_edk2.sh abl|xbl"; exit 1;;
esac
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$ROOT/build/edk2
RESULT=$OUT/workspace/Build/tf2-$1/RELEASE_CLANG38/$FILE
mkdir -p "$OUT"
rm -f "$RESULT"   # otherwise an old one can be taken for a new one
cd "$ROOT/edk2-msm"
./build.sh --device "tf2-$1" -O "$OUT"
cp "$RESULT" "$ROOT/build/"
echo "built build/$(basename "$FILE")"
