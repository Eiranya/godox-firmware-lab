"""Build the ordinary iT32 V1.18 dark standby overlay."""
from hashlib import md5, sha256
import os
from pathlib import Path
from struct import unpack_from
from subprocess import run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / 'it32-level-touch/expanded-candidate/iT32_V1.18.bin'
OUTPUT = HERE / 'candidate/iT32_V1.18.bin'
PIN = '1e5b1c72ad887b5ba427562248cc71f979e6bd45d4bcc38def91d609dd64a250'
APP = 0x0800c000
BODY = 0xe1000
SLOTS = {0x08035acc:4, 0x0802f3c0:4, 0x0808fb40:128}

def build():
    parent = BASE.read_bytes()
    assert sha256(parent).hexdigest() == PIN
    image = bytearray(parent)
    zig = os.environ['IT32_ZIG']
    with TemporaryDirectory() as tmp:
        out = Path(tmp)/'guard.elf'
        run([zig,'cc','-target','thumb-freestanding-eabi','-mcpu=cortex_m4','-nostdlib',
             '-Wl,--no-gc-sections','-Wl,-T,guard.ld','-Wl,-e,0x08035acc','guard.S','-o',out],cwd=HERE,check=True)
        elf = out.read_bytes()
    shoff, = unpack_from('<I',elf,32)
    stride, count = unpack_from('<HH',elf,46)
    seen = set()
    for i in range(count):
        _, kind, flags, addr, pos, size, *_ = unpack_from('<10I',elf,shoff+i*stride)
        if not flags & 2 or not size:
            continue
        assert kind == 1 and not flags & 1 and addr not in seen and size <= SLOTS[addr]
        if addr in (0x08035acc,0x0802f3c0): assert size == 4
        seen.add(addr)
        off = addr-APP
        if addr == 0x0808fb40: assert parent[off:off+size] == b'\xff'*size
        image[off:off+size] = elf[pos:pos+size]
        print(f'{addr:08x} {size} bytes')
    assert seen == SLOTS.keys() and image[0xa0000:] == parent[0xa0000:]
    image[BODY:BODY+16] = md5(image[:BODY]).digest()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(image)
    print(sha256(image).hexdigest(),OUTPUT)

if __name__ == '__main__': build()
