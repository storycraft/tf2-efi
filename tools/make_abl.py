"""Stock ABL + build/SM6225_UEFI.fd + build/fastboot.efi -> flashable, test signed ABL image.

usage: uv run tools/make_abl.py STOCK_ABL.bin OUT.elf

The image is built like the stock one: ELF > volume > LZMA file > volume 046fae99 with the program
"LinuxLoader". That program is our AblEntry; it loads the drivers in VOLUME_FILE and starts the menu.
"""
import hashlib, struct, sys, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "qtestsign")]
from fv import LZMA_GUID, ffs, files, lzma_best, name, sec, unlzma, volume
from sign import sign
from mbn.elf import Elf

STOCK_FILE = uuid.UUID("c1d3f0a8-52b7-4e6c-8f2a-709b1ed4365b")      # same as in AblEntry.c
VOLUME_FILE = uuid.UUID("e8a46b12-0d9f-4735-b6c8-15fa823d6047")     # same as in AblEntry.c
FASTBOOT_FILE = uuid.UUID("0f9a1c52-6f0e-4c7b-9d5e-3b1f6a2c8d41")   # same as in UiApp
ENTRY_FILE = uuid.UUID("f536d559-459f-48fa-8bbc-43b554ecae8d")
HII = uuid.UUID("64d1f3b8-90ce-4a27-8d53-1eb7260af94c")           # PRIVATE_HII_PROTOCOL_GUID
STOCK_HII = uuid.UUID("ef9fc172-a1b2-4693-b327-6d32fc416042")     # gEfiHiiDatabaseProtocolGuid
VOLUME_NAME = uuid.UUID("5c0b9e27-41d8-4f6a-9a73-e2d61f08b4c5")
PARTITION = 1 << 20
# In this order: the menu drivers need our PcdDxe and Tf2HiiDatabase when they start.
MODULES = ["PcdDxe", "Tf2HiiDatabase", "BdsDxe", "Tf2UiApp", "SmbiosDxe", "AcpiTableDxe", "AcpiPlatform", "AcpiTables", "DisplayEngine",
           "SetupBrowser", "Ext4Dxe", "OsRuntimeDxe", "DeviceTree", "DeviceTreeDxe", "UsbHostDxe", "XhciDxe",
           "UsbBusDxe", "UsbKbDxe", "UsbMassStorageDxe"]


def checked(vol):
    """Set length, block map and checksum of a volume."""
    vol = bytearray(vol)
    head, size = struct.unpack_from("<H", vol, 0x30)[0], struct.unpack_from("<I", vol, 0x3C)[0]
    assert len(vol) % size == 0
    struct.pack_into("<Q", vol, 0x20, len(vol))
    struct.pack_into("<I", vol, 0x38, len(vol) // size)
    struct.pack_into("<H", vol, 0x32, 0)
    struct.pack_into("<H", vol, 0x32, -sum(struct.unpack_from(f"<{head // 2}H", vol)) & 0xFFFF)
    return bytes(vol)


def first_file(vol):
    ext = struct.unpack_from("<H", vol, 0x34)[0]
    return (ext + struct.unpack_from("<I", vol, ext + 16)[0] + 7) & ~7 if ext else struct.unpack_from("<H", vol, 0x30)[0]


def sections(*parts):
    out = b""
    for kind, data in parts:
        out += b"\0" * (-len(out) % 4) + sec(kind, data)
    return out


def ui(text):
    return 0x15, (text + "\0").encode("utf-16le")


def pe(f):
    return next(x for t, x in f["s"] if t == 0x10)


def filled(vol_head, mods, block):
    body = vol_head
    for m in mods:
        body += b"\xff" * (-len(body) % 8) + m
    return checked(body + b"\xff" * (-len(body) % block))


def inner_volume(stock_abl, modules, entry, fastboot):
    """The volume 046fae99: modules is the list of whole files for the menu."""
    outer = load_segment(stock_abl)
    f = first_file(outer)
    guided = outer[f + 24:]
    off = struct.unpack_from("<H", guided, 20)[0]
    plain = unlzma(guided[off:int.from_bytes(guided[:3], "little")])
    p = 0
    while plain[p + 3] != 0x17:
        p = (p + int.from_bytes(plain[p:p + 3], "little") + 3) & ~3
    head = 8 if plain[p:p + 3] == b"\xff\xff\xff" else 4
    vol = plain[p + head:]
    loader = next(m for m in files(outer) if name(m) == "LinuxLoader")
    assert loader["g"] == ENTRY_FILE
    nested = volume([m["raw"] for m in modules] + [ffs(FASTBOOT_FILE, 9, sections((0x10, fastboot), ui("Fastboot")))], VOLUME_NAME)
    mods = [ffs(ENTRY_FILE, 9, sections((0x10, entry), ui("LinuxLoader"))),
            ffs(STOCK_FILE, 9, sections((0x10, pe(loader)), ui("StockLoader"))),
            ffs(VOLUME_FILE, 2, sections((0x19, nested)))]
    return plain[:p], filled(vol[:first_file(vol)], mods, struct.unpack_from("<I", vol, 0x3C)[0]), pe(loader)


def load_segment(elf):
    seg = Elf.parse(elf).phdrs[2]
    return elf[seg.p_offset:seg.p_offset + seg.p_filesz]


def check(img, stock, inner, modules, loader, fastboot):
    ok = lambda what, x: print(" PASS" if x else " FAIL", what) or (x or bad.append(what))
    bad = []
    new, old = Elf.parse(img), Elf.parse(stock)
    a, b = new.phdrs, old.phdrs
    ok("ELF header like stock", img[:24] == stock[:24] and new.ehdr.e_entry == old.ehdr.e_entry and len(a) == len(b) == 3)
    ok("segment types, flags, addresses and alignment like stock",
       all((x.p_type, x.p_flags, x.p_align) == (y.p_type, y.p_flags, y.p_align) for x, y in zip(a, b))
       and a[2].p_paddr == b[2].p_paddr and a[2].p_offset % a[2].p_align == 0 and a[2].p_filesz == a[2].p_memsz)
    ok(f"fits: {len(img)} of {PARTITION} bytes", len(img) <= PARTITION)
    h, k = img[a[1].p_offset:], stock[b[1].p_offset:]
    ok("hash header version and image id like stock", h[:8] == k[:8])
    qti, oem = struct.unpack_from("<2I", h, 40)
    table = h[48 + qti + oem:]
    ok("metadata like stock", h[40:48 + qti + oem] == k[40:48 + qti + oem])
    hashes = [hashlib.sha384(img[s.p_offset:s.p_offset + s.p_filesz]).digest() for s in a]
    ok("hash table", table[:48] == hashes[0] and table[48:96] == bytes(48) and table[96:144] == hashes[2])
    top = files(load_segment(img))
    by = {name(m): m for m in top}
    ok("stock loader inside is unchanged", by["StockLoader"]["g"] == STOCK_FILE and pe(by["StockLoader"]) == loader)
    ok("LinuxLoader is our start program", by["LinuxLoader"]["g"] == ENTRY_FILE and pe(by["LinuxLoader"]) != loader)
    ok("nothing the stock XBL would start on its own", not [name(m) for m in top if m["t"] not in (2, 9, 0xB, 0xF0)])
    nested = next(m for m in top if m["g"] == VOLUME_FILE)["s"][0][1]
    got = {str(m["g"]): m for m in files(nested)}
    ok(f"all {len(modules)} modules inside, unchanged", all(got[str(m["g"])]["raw"] == m["raw"] for m in modules))
    users = [m for m in modules if any(t == 0x10 and STOCK_HII.bytes_le in x for t, x in m["s"]) and name(m) != "Tf2HiiDatabase"]
    ok(f"{len(users)} modules use our HII database: " + ", ".join(map(name, users)), users and all(HII.bytes_le in pe(m) for m in users))
    ok("fastboot.efi inside, unchanged", pe(got[str(FASTBOOT_FILE)]) == fastboot)
    if bad:
        sys.exit("bad image: " + ", ".join(bad))


def main(stock, out):
    stock = Path(stock).read_bytes()
    fastboot = (ROOT / "build/fastboot.efi").read_bytes()
    built = {name(f): f for f in files((ROOT / "build/SM6225_UEFI.fd").read_bytes())}
    modules = [built[n] for n in MODULES]
    pre, inner, loader = inner_volume(stock, modules, pe(built["AblEntry"]), fastboot)

    size = len(inner) + 4
    fv = (size.to_bytes(3, "little") + b"\x17" if size < 0xFFFFFF else b"\xff\xff\xff\x17" + struct.pack("<I", size + 4)) + inner
    outer = load_segment(stock)
    start = first_file(outer)
    f = outer[start:start + 24]
    body = sec(2, LZMA_GUID.bytes_le + struct.pack("<HH", 24, 1) + lzma_best(pre + fv))
    new = filled(outer[:start], [ffs(uuid.UUID(bytes_le=f[:16]), f[18], body)], struct.unpack_from("<I", outer, 0x3C)[0])
    new += b"\xff" * (-len(new) % 4096)
    new = checked(new)

    elf = Elf.parse(stock)
    seg = elf.phdrs[2]
    seg.data, seg.p_filesz, seg.p_memsz = new, len(new), len(new)
    img = sign(elf, "abl", stock)
    print("volume", len(inner), "compressed", len(new))
    check(img, stock, inner, modules, loader, fastboot)
    Path(out).write_bytes(img)
    print("sha256", hashlib.sha256(img).hexdigest())


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
