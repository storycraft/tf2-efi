"""Test sign an image with qtestsign. A board with secure boot does not take it."""
import struct, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "qtestsign"))
from mbn.elf import Elf


def sign(elf, kind, stock):
    """Sign elf. Image id and metadata come from the stock image, the hash table does not cover them."""
    with tempfile.TemporaryDirectory() as t:
        plain, signed = Path(t) / "plain.elf", Path(t) / "signed.elf"
        with open(plain, "wb") as o:
            elf.save(o)
        subprocess.run([sys.executable, "-B", str(ROOT / "qtestsign/qtestsign.py"), "-v", "6", "-o", str(signed), kind, str(plain)],
                       check=True, stdout=subprocess.DEVNULL)
        img = bytearray(signed.read_bytes())
    dst, src = Elf.parse(bytes(img)).phdrs[1].p_offset, Elf.parse(stock).phdrs[1].p_offset
    assert struct.unpack_from("<2I", img, dst + 40) == struct.unpack_from("<2I", stock, src + 40) == (0, 120)
    img[dst:dst + 4] = stock[src:src + 4]
    img[dst + 48:dst + 168] = stock[src + 48:src + 168]
    return bytes(img)
