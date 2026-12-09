"""Rebuild the idle overlay against the pinned ordinary V1.18 package."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORK = HERE.parent.parent / '2026-12-08/gen/work'
BASE = '723e769c69ceb397188023f2faa22dc487dca772c46460678be9fce7b14d843b'
APP = 0x0800c000
BODY = 0xe1000


def build(source, output, zig):
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != BASE or source.resolve() == output.resolve():
        raise ValueError('supply the pinned 723e769c image and a separate output')
    image = bytearray(raw)
    with TemporaryDirectory() as tmp:
        elf = Path(tmp) / 'master.elf'
        subprocess.run([zig, 'cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_m4',
                        '-nostdlib', '-Wl,-e,model_idle', '-Wl,-T,master.ld', 'master.S', '-o', elf], cwd=HERE, check=True)
        data = elf.read_bytes()
    start, = struct.unpack_from('<I', data, 32)
    size, count = struct.unpack_from('<HH', data, 46)
    regions = {}
    for i in range(count):
        _, kind, flags, addr, pos, n, *_ = struct.unpack_from('<10I', data, start + i*size)
        if flags & 2 and n:
            assert kind == 1 and addr not in regions
            regions[addr] = data[pos:pos+n]
    assert set(regions) == {0x08055d7a, 0x0808de48, 0x0808b658, 0x0808d178}
    # Keep the original fast-path branch ending at de4a and its literal at dec8.
    for addr, payload in regions.items():
        offset = addr - APP
        if addr == 0x0808de48:
            offset += 2
            payload = payload[2:]
        if addr == 0x0808d178:
            assert raw[offset:offset+len(payload)] == b'\xff' * len(payload)
        image[offset:offset+len(payload)] = payload
    assert image[0xa0000:] == raw[0xa0000:]
    image[BODY:BODY+16] = hashlib.md5(image[:BODY]).digest()
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_bytes(image)
    print(hashlib.sha256(image).hexdigest(), output, {hex(k):len(v) for k,v in regions.items()})


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--zig', type=Path, default=WORK/'toolchain/ziglang/zig')
    a = p.parse_args()
    build(a.source, a.output, a.zig.resolve())
