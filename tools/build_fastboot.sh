#!/bin/bash
# Build Qualcomm's fastboot.efi (submodule fastboot) with fastboot.patch -> build/fastboot.efi
# Needs Rust with the target aarch64-unknown-uefi.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SRC=$ROOT/build/fastboot-src     # patched here, the submodule stays as it is
rm -rf "$SRC"
mkdir -p "$SRC"
git -C "$ROOT/fastboot" archive HEAD | tar -x -C "$SRC"
patch -d "$SRC" -p1 < "$ROOT/tools/fastboot.patch"
cd "$SRC"
cargo build --locked --release --target aarch64-unknown-uefi --target-dir "$ROOT/build/fastboot"
cp "$ROOT/build/fastboot/aarch64-unknown-uefi/release/fastboot.efi" "$ROOT/build/"
echo "built build/fastboot.efi"
