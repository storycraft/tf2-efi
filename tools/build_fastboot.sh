#!/bin/bash
# Build Qualcomm's fastboot.efi with fastboot.patch -> build/fastboot.efi
# Needs Rust with the target aarch64-unknown-uefi.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SRC=$ROOT/build/fastboot
if [ ! -d "$SRC" ]; then
  git clone https://github.com/qualcomm/fastboot.efi "$SRC"
  git -C "$SRC" checkout -q b19f5861648dd355c75939b62ae041c5f184750a
  git -C "$SRC" apply "$ROOT/tools/fastboot.patch"
fi
cd "$SRC"
cargo build --locked --release --target aarch64-unknown-uefi
cp target/aarch64-unknown-uefi/release/fastboot.efi "$ROOT/build/"
echo "built build/fastboot.efi"
