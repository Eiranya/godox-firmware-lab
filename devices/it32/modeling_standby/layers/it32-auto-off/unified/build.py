"""Build the ordinary iT32 V1.18 unified idle timeout overlay."""
from hashlib import md5, sha256
import os
from pathlib import Path
from struct import unpack_from
from subprocess import run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / 'iT32-V1.18-造型灯长按独亮验证/iT32_V1.18.bin'
OUTPUT = ROOT / 'iT32-V1.18-待机统一关机验证/iT32_V1.18.bin'
PIN = '2549a2192424cd6f59df34d44cc6a5e82a2862c797a9bdedf9a908ae140ca7d5'
APP = 0x0800c000
BODY = 0xe1000
SLOTS = {0x08023854:4, 0x0802eeea:4, 0x0802ef74:20, 0x0802f03a:4, 0x0808f9d0:128}

def build():
    parent = BASE.read_bytes()
    assert sha256(parent).hexdigest() == PIN
    image = bytearray(parent)
    zig = os.environ['IT32_ZIG']
    with TemporaryDirectory() as tmp:
        out = Path(tmp)/'timer.elf'
        run([zig,'cc','-target','thumb-freestanding-eabi','-mcpu=cortex_m4','-nostdlib',
             '-Wl,--no-gc-sections','-Wl,-T,timer.ld','-Wl,-e,0x08023854','timer.S','-o',out],cwd=HERE,check=True)
        elf = out.read_bytes()
    shoff, = unpack_from('<I',elf,32)
    stride, count = unpack_from('<HH',elf,46)
    seen = set()
    for i in range(count):
        _, kind, flags, addr, pos, size, *_ = unpack_from('<10I',elf,shoff+i*stride)
        if not flags & 2 or not size:
            continue
        assert kind == 1 and not flags & 1 and addr not in seen and size <= SLOTS[addr]
        if addr in (0x08023854,0x0802eeea,0x0802f03a): assert size == 4
        seen.add(addr)
        off = addr-APP
        if addr == 0x0808f9d0: assert parent[off:off+size] == b'\xff'*size
        image[off:off+size] = elf[pos:pos+size]
        print(f'{addr:08x} {size} bytes')
    assert seen == SLOTS.keys() and image[0xa0000:] == parent[0xa0000:]
    image[BODY:BODY+16] = md5(image[:BODY]).digest()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(image)
    print(sha256(image).hexdigest(),OUTPUT)

if __name__ == '__main__': build()
