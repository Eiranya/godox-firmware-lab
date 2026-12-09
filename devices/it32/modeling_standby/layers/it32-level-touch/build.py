"""Build the ordinary iT32 V1.18 model brightness overlay."""
from hashlib import md5, sha256
import os
from pathlib import Path
from struct import unpack_from
from subprocess import run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / 'iT32-V1.18-待机统一关机验证/iT32_V1.18.bin'
OUTPUT = ROOT / 'iT32-V1.18-造型灯滑动调光验证/iT32_V1.18.bin'
PIN = 'e483a296ac60e75157019bb121f53048c944c7de63bfd91f2e0b73047a158b55'
APP = 0x0800c000
BODY = 0xe1000
CODE = 0x0808fa38
SLOTS = {0x0808bb0a:4, 0x0808bebc:4, 0x0808bf50:4, 0x0808bf58:4,
         0x0808bff8:4, 0x0808c502:4, 0x0808c73e:1, 0x0808f6f0:4, CODE:256}

def build(page_swipe=False, expanded=False):
    page_swipe = page_swipe or expanded
    slots = SLOTS.copy()
    output = OUTPUT
    if page_swipe:
        output = HERE / 'edge-candidate/iT32_V1.18.bin'
    if expanded:
        output = HERE / 'expanded-candidate/iT32_V1.18.bin'
        slots.update({0x0808bb68: 4, 0x0808bf78: 2, CODE: 320})
    parent = BASE.read_bytes()
    assert sha256(parent).hexdigest() == PIN
    image = bytearray(parent)
    zig = os.environ['IT32_ZIG']
    with TemporaryDirectory() as tmp:
        out = Path(tmp)/'levels.elf'
        run([zig,'cc',*(['-DPAGE_SWIPE'] if page_swipe else []),*(['-DEXPANDED_GESTURE'] if expanded else []),'-target','thumb-freestanding-eabi','-mcpu=cortex_m4','-nostdlib',
             '-Wl,--no-gc-sections','-Wl,-T,levels.ld','-Wl,-e,0x0808bb0a','levels.S','-o',out],cwd=HERE,check=True)
        elf = out.read_bytes()
    shoff, = unpack_from('<I',elf,32)
    stride, count = unpack_from('<HH',elf,46)
    seen = set()
    for i in range(count):
        _, kind, flags, addr, pos, size, *_ = unpack_from('<10I',elf,shoff+i*stride)
        if not flags & 2 or not size:
            continue
        assert kind == 1 and not flags & 1 and addr not in seen and size <= slots[addr]
        if addr != CODE: assert size == slots[addr]
        seen.add(addr)
        off = addr-APP
        if addr == CODE: assert parent[off:off+size] == b'\xff'*size
        image[off:off+size] = elf[pos:pos+size]
        print(f'{addr:08x} {size} bytes')
    assert seen == slots.keys() and image[0xa0000:] == parent[0xa0000:]
    image[BODY:BODY+16] = md5(image[:BODY]).digest()
    output.parent.mkdir(exist_ok=True)
    output.write_bytes(image)
    print(sha256(image).hexdigest(),output)

if __name__ == '__main__':
    import argparse
    args = argparse.ArgumentParser()
    args.add_argument('--page-swipe', action='store_true')
    args.add_argument('--expanded', action='store_true')
    opts = args.parse_args()
    build(opts.page_swipe, opts.expanded)
