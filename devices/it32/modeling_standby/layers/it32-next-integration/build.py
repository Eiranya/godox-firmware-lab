"""Merge independently built overlays over the same pinned ordinary iT32 image."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
FLASH = HERE.parent
WORK = FLASH.parent / '2026-12-08/gen/work'
SOURCE = FLASH / 'iT32-V1.18-主控浅睡验证/iT32_V1.18.bin'
PIN = 'b9e1d2eff21c6a55c8d62c7ac9c0e1ebcac1fb9d3277aea5b40896bdc6084c1e'
APP, X5, BODY = 0x0800c000, 0xa0000, 0xe1000


def valid(package):
    return len(package) == 921640 and hashlib.md5(package[:BODY]).digest() == package[BODY:BODY+16]


def assemble(zig, directory, stem, entry, limits):
    with tempfile.TemporaryDirectory() as tmp:
        elf = Path(tmp) / (stem+'.elf')
        subprocess.run([zig,'cc','-target','thumb-freestanding-eabi','-mcpu=cortex_m4','-nostdlib',
                        '-Wl,-e,'+entry,'-Wl,-T,'+stem+'.ld',stem+'.S','-o',elf], cwd=directory, check=True)
        data = elf.read_bytes()
    start, = struct.unpack_from('<I', data, 32)
    size, count = struct.unpack_from('<HH', data, 46)
    for i in range(count):
        _, kind, flags, addr, pos, n, *_ = struct.unpack_from('<10I', data, start+i*size)
        if flags & 2 and n:
            limit = limits.pop(addr)
            if kind != 1 or n > limit:
                raise ValueError(f'geometry section {addr:x} does not fit')
            yield addr, data[pos:pos+n] + b'\xff'*(limit-n)
    if limits:
        raise ValueError('missing geometry code')


def build(output, layers, zig):
    base = SOURCE.read_bytes()
    if hashlib.sha256(base).hexdigest() != PIN or not valid(base):
        raise ValueError('baseline integrity')
    if output.resolve() in {p.resolve() for p in (SOURCE,*layers)}:
        raise ValueError('output must be separate')
    merged = bytearray(base)
    covered = set()
    for directory,stem,entry,sizes in ((HERE,'key','key_at',{0x0808b88c:176,0x0808b93c:124}),
                                       (HERE/'encoder','encoder','encoder',{0x08014384:38})):
        for addr,payload in assemble(zig,directory,stem,entry,sizes):
            off = addr-APP
            merged[off:off+len(payload)] = payload
            covered.update(range(off,off+len(payload)))
    for layer in layers:
        raw = layer.read_bytes()
        if not valid(raw) or raw[X5:BODY] != base[X5:BODY] or raw[BODY+16:] != base[BODY+16:]:
            raise ValueError(f'incompatible layer {layer}')
        for off,(a,b) in enumerate(zip(base[:X5],raw[:X5])):
            if a != b:
                if off in covered:
                    raise ValueError(f'layer collision at {APP+off:08x}')
                covered.add(off)
                merged[off] = b
    merged[BODY:BODY+16] = hashlib.md5(merged[:BODY]).digest()
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_bytes(merged)
    print(hashlib.sha256(merged).hexdigest(),output)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('layers',nargs='*',type=Path)
    parser.add_argument('--zig',type=Path,default=WORK/'toolchain/ziglang/zig')
    args=parser.parse_args()
    build(args.output, args.layers, args.zig.resolve())
