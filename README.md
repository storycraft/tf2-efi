# tf2-efi

UEFI boot menu for the tf2 board (Qualcomm SM6225), started from the ABL partition.

- **ABL image**: boot menu, ACPI tables, device tree for Linux, ext4 and USB host drivers, [fastboot.efi](https://github.com/qualcomm/fastboot.efi),
  and the stock ABL to start Android. Works with the stock XBL.
- **XBL image** (optional): the stock XBL with a prompt at power on to enter EDL mode.

The images are signed with test keys, so they only work on a board **without secure boot**. A bad image can leave the
board without a display or fastboot. Keep a backup of `abl` and `xbl`, and a way to flash in EDL mode.

## Build

The finished images contain parts of the stock firmware, so they are not published here. GitHub Actions builds our parts;
the tools put them together with a dump of your own `abl` and `xbl` partitions.

```sh
git clone https://github.com/storycraft/tf2-efi && cd tf2-efi
git submodule update --init        # not --recursive, the build gets what it needs
```

1. Put `SM6225_UEFI.fd`, `EdlPrompt.efi` and `fastboot.efi` in `build/`. Either download the artifacts of the latest
   [build](https://github.com/storycraft/tf2-efi/actions), or build them on Linux (on WSL, outside of `/mnt`):

   ```sh
   sudo apt install build-essential uuid-dev acpica-tools nasm gettext gcc-aarch64-linux-gnu clang lld llvm device-tree-compiler
   tools/build_edk2.sh abl
   tools/build_edk2.sh xbl
   rustup target add aarch64-unknown-uefi
   tools/build_fastboot.sh
   ```

2. Make the images with [uv](https://docs.astral.sh/uv/), which gets the Python packages by itself. This works on Linux and
   Windows, and checks each image against the stock one:

   ```sh
   uv run tools/make_abl.py stock_abl.bin abl.elf
   uv run tools/make_xbl.py stock_xbl.bin xbl.elf
   ```

3. Flash `abl.elf` to `abl_b`, and `xbl.elf` to `xbl_b` if you want the EDL prompt.

In the menu, volume down goes to the next entry and power selects it.

The stock XBL leaves 245 MiB of RAM out of the EFI memory list. The menu adds it when it starts Linux or Windows, so they get as
much as Android.

Linux gets the device tree from the firmware, so the boot loader needs none. It is written for the drivers of the unchanged kernel
(tested with 7.0): storage, USB, touch, keys, Wi-Fi, Bluetooth and sound. The last three also need the board's own firmware files.
The graphics chip, the panel, the video decoder and the cameras need extra drivers. Windows uses the ACPI tables.

## Source

| Path | Content |
|---|---|
| `edk2-msm` | firmware source, in `Platform/tf2` ([fork](https://github.com/storycraft/edk2-msm), branch `device-tf2`) |
| `fastboot` | [fastboot.efi](https://github.com/qualcomm/fastboot.efi) of Qualcomm; the build applies `tools/fastboot.patch` |
| `qtestsign` | signs with test keys |
| `tools` | build and image tools |
