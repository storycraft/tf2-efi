#!/bin/bash
# Build fastboot.efi from the source in fastboot/ -> build/fastboot.efi
# Needs Rust with the target aarch64-unknown-uefi.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT/fastboot"
cargo build --locked --release --target aarch64-unknown-uefi --target-dir "$ROOT/build/fastboot"
cp "$ROOT/build/fastboot/aarch64-unknown-uefi/release/fastboot.efi" "$ROOT/build/"
echo "built build/fastboot.efi"
