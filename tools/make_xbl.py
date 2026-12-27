"""Stock XBL + build/EdlPrompt.efi -> flashable, test signed XBL image.

usage: uv run tools/make_xbl.py STOCK_XBL.bin OUT.elf

Two files of the stock core change, nothing else:
  QcomChargerApp  our EdlPrompt takes its place. QcomBds starts it by its name.
  uefipil.cfg     ABL is out of the [AUTO] list, so EdlPrompt loads it and not PILDxe before the display is on.
"""
import hashlib, struct, sys, zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "qtestsign")]
from make_abl import first_file, pe, sections, ui
from fv import ffs, files, name
from sign import sign
from mbn.elf import Elf

CORE, SEC = 16, 11     # segments: UEFI core, xbl_sec
OUTER = 0x42430       # in the core: the file with the compressed volume
AUTO_OLD, AUTO_NEW = b"[AUTO]\nABL\n##SPSS\n", b"[AUTO]\n#ABL\n#SPSS\n"


def unpack(core):
    """Returns (head of the file, start of the volume, plain data)."""
    f = core[OUTER:]
    data = 24 + struct.unpack_from("<H", f, 24 + 20)[0]
    plain = zlib.decompressobj(31).decompress(f[data:int.from_bytes(f[20:23], "little")])
    p = 0
    while plain[p + 3] != 0x17:
        p = (p + int.from_bytes(plain[p:p + 3], "little") + 3) & ~3
    return f[:data], p + (8 if plain[p:p + 3] == b"\xff\xff\xff" else 4), plain


def walk(vol):
    p = first_file(vol)
    while p + 24 <= len(vol):
        n = int.from_bytes(vol[p + 20:p + 23], "little")
        if n < 24 or n == 0xFFFFFF:
            break
        yield p, n
        p = (p + n + 7) & ~7


def pad(n):
    """A pad file of n bytes."""
    h = bytearray(b"\xff" * 16 + b"\0\xaa\xf0\0" + n.to_bytes(3, "little") + b"\xf8")
    h[16] = (-sum(h[:16]) - sum(h[18:23])) & 255
    return bytes(h) + b"\xff" * (n - 24)


def patch(core, plain, start, prompt):
    """Every other file keeps its place, so nothing else can change."""
    out, stock = bytearray(plain), {str(f["g"]): f for f in files(core)}
    app = next(f for f in stock.values() if name(f) == "QcomChargerApp")
    cfg = next(f for f in stock.values() if name(f) == "uefipil.cfg")
    done = []
    for p, n in walk(plain[start:]):
        p += start
        raw = plain[p:p + n]
        if raw == app["raw"]:
            new = ffs(app["g"], app["t"], sections(ui("QcomChargerApp"), (0x10, prompt)))
            room, used = (n + 7) & ~7, (len(new) + 7) & ~7
            assert room - used >= 24
            out[p:p + room] = new + b"\xff" * (used - len(new)) + pad(room - used)
            done.append("QcomChargerApp")
        elif raw == cfg["raw"]:
            assert raw.count(AUTO_OLD) == 1 and len(AUTO_OLD) == len(AUTO_NEW)
            new = bytearray(raw.replace(AUTO_OLD, AUTO_NEW))
            if new[19] & 0x40:
                new[17] = -sum(new[24:]) & 255
            out[p:p + n] = new
            done.append("uefipil.cfg")
    assert sorted(done) == ["QcomChargerApp", "uefipil.cfg"], done
    assert len(out) == len(plain)
    return bytes(out)


def make_core(stock, prompt):
    core = bytearray(stock)
    head, start, plain = unpack(core)
    c = zlib.compressobj(9, zlib.DEFLATED, 31, 9)
    z = c.compress(patch(stock, plain, start, prompt)) + c.flush()
    head = bytearray(head)
    size = len(head) + len(z)
    room = len(core) - OUTER
    print("compressed", size, "of", room, "left", room - size)
    assert size <= room
    head[20:23] = size.to_bytes(3, "little")
    head[24:27] = (size - 24).to_bytes(3, "little")
    head[16] = 0
    head[16] = (-sum(head[:16]) - sum(head[18:23])) & 255
    if head[19] & 0x40:
        head[17] = -(sum(head[24:]) + sum(z)) & 255
    core[OUTER:] = bytes(head) + z + b"\xff" * (room - size)
    return bytes(core)


def segment(d, p):
    return d[p.p_offset:p.p_offset + p.p_filesz]


def check(img, stock, prompt):
    bad = []
    ok = lambda what, x: print(" PASS" if x else " FAIL", what) or (x or bad.append(what))
    a, b = Elf.parse(img).phdrs, Elf.parse(stock).phdrs
    ok("ELF header like stock", img[:64] == stock[:64])
    ok("segments like stock", len(a) == len(b) and all(
        (x.p_type, x.p_flags, x.p_vaddr, x.p_paddr, x.p_align) == (y.p_type, y.p_flags, y.p_vaddr, y.p_paddr, y.p_align)
        and (i == 1 or (x.p_filesz, x.p_memsz) == (y.p_filesz, y.p_memsz)) for i, (x, y) in enumerate(zip(a, b))))
    ok("every segment except the core unchanged", all(segment(img, a[i]) == segment(stock, b[i]) for i in range(2, len(a)) if i != CORE))
    h, k = a[1].p_offset, b[1].p_offset
    ok("image id and metadata like stock", img[h:h + 8] == stock[k:k + 8] and img[h + 48:h + 168] == stock[k + 48:k + 168])
    table = [img[h + 168 + 48 * i:h + 216 + 48 * i] for i in range(len(a))]
    ok("hash table", all(t == (hashlib.sha384(segment(img, p)).digest() if p.p_filesz and i != 1 else bytes(48))
                         for i, (t, p) in enumerate(zip(table, a))))
    ok(f"fits: {len(img)} of {len(stock)} bytes", len(img) <= len(stock))
    core, stock_core = segment(img, a[CORE]), segment(stock, b[CORE])
    ok("nothing before the compressed volume changed", core[:OUTER] == stock_core[:OUTER])
    old = [f for f in files(stock_core) if f["t"] != 0xF0 and f["t"] != 0xB]
    new = [f for f in files(core) if f["t"] != 0xF0 and f["t"] != 0xB]
    ok(f"the same {len(old)} files in the same order", [(f["g"], f["t"], f["a"], name(f)) for f in old] == [(f["g"], f["t"], f["a"], name(f)) for f in new])
    diff = [(a, b) for a, b in zip(old, new) if a["raw"] != b["raw"]]
    ok("only QcomChargerApp and uefipil.cfg differ", sorted(name(a) for a, b in diff) == ["QcomChargerApp", "uefipil.cfg"])
    by = {name(b): b for a, b in diff}
    ok("QcomChargerApp is our prompt", pe(by["QcomChargerApp"]) == prompt)
    text = next(x for t, x in by["uefipil.cfg"]["s"] if t == 0x19)
    lists = {}
    for line in text.decode("latin1").splitlines():
        if line.startswith("["):
            at = lists.setdefault(line, [])
        elif line and not line.startswith("#"):
            at.append(line)
    ok("ABL is allowed, but not loaded on its own", lists["[RETAIL]"] == ["ABL", "ImageFv", "SPSS"] and lists["[AUTO]"] == [] and lists["[ABL]"])
    if bad:
        sys.exit("bad image: " + ", ".join(bad))


def main(stock, out):
    stock = Path(stock).read_bytes()
    prompt = (ROOT / "build/EdlPrompt.efi").read_bytes()
    elf = Elf.parse(stock)
    elf.phdrs[CORE].data = make_core(segment(stock, elf.phdrs[CORE]), prompt)
    # Order in the file: like the program headers, xbl_sec last. This layout is tested on the board.
    pos = 0x1000
    for p in [p for p in elf.phdrs[2:] if p != elf.phdrs[SEC]] + [elf.phdrs[SEC]]:
        p.p_offset = pos
        pos = (pos + p.p_filesz + 15) & ~15
    del elf.phdrs[:2]     # the stock hashes, qtestsign makes new ones
    elf.ehdr.e_phnum = len(elf.phdrs)
    img = sign(elf, "sbl1", stock)
    check(img, stock, prompt)
    Path(out).write_bytes(img)
    print("sha256", hashlib.sha256(img).hexdigest())


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
