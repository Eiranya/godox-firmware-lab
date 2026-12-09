"""Build the independent RF and group-query overlay on a sealed b9e1 package."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory

HERE = Path(__file__).resolve().parent
FLASH = HERE.parent
WORK = FLASH.parent / '2026-12-08/gen/work'
SOURCE = FLASH / 'iT32-V1.18-主控浅睡验证/iT32_V1.18.bin'
BASE_SHA = 'b9e1d2eff21c6a55c8d62c7ac9c0e1ebcac1fb9d3277aea5b40896bdc6084c1e'
APP, X5, BODY = 0x0800c000, 0xa0000, 0xe1000
ZIG = WORK / 'toolchain/ziglang/zig'
OUTPUT = HERE / 'candidate/iT32_V1.18.bin'
# Owned intervals end before the next entry. The linker emits only live bytes.
SLOTS = {
    0x0802750e: 0x08027526, 0x0802771e: 0x08027726,
    0x0808b34c: 0x0808b3a6, 0x0808b574: 0x0808b5a0,
    0x0808b5a0: 0x0808b5d2, 0x0808b678: 0x0808b67c,
    0x0808d178: 0x0808d1ac, 0x0808de4a: 0x0808debc,
}


def linked(zig):
    with TemporaryDirectory() as tmp:
        elf = Path(tmp) / 'next.elf'
        subprocess.run([str(zig), 'cc', '-target', 'thumb-freestanding-eabi',
                        '-mcpu=cortex_m4', '-nostdlib', '-Wl,--build-id=none',
                        '-Wl,-e,model_poll', '-Wl,-T,next.ld', 'next.S', '-o', elf],
                       cwd=HERE, check=True)
        data = elf.read_bytes()
    start, = struct.unpack_from('<I', data, 32)
    size, count = struct.unpack_from('<HH', data, 46)
    parts = {}
    for index in range(count):
        _, kind, flags, address, pos, length, *_ = struct.unpack_from('<10I', data, start + index * size)
        if not flags & 2 or not length:
            continue
        if kind != 1 or address in parts or address + length > SLOTS.get(address, 0):
            raise ValueError(f'invalid loadable section at {address:#010x}')
        parts[address] = data[pos:pos + length]
    if parts.keys() != SLOTS.keys():
        raise ValueError('link omitted an overlay section')
    return parts


def check_base(image):
    if len(image) != BODY + 40 or hashlib.sha256(image).hexdigest() != BASE_SHA:
        raise ValueError('requires the pinned b9e1 shallow-sleep package')


def install(image, parts):
    for address, end in SLOTS.items():
        image[address - APP:end - APP] = parts[address].ljust(end - address, b'\xff')


def apply(image: bytearray, zig=ZIG):
    """Install application changes on a fresh b9e1 bytearray. Caller seals MD5."""
    if not isinstance(image, bytearray):
        raise TypeError('apply requires a bytearray')
    check_base(image)
    install(image, linked(zig))


def seal(image):
    image[BODY:BODY + 16] = hashlib.md5(memoryview(image)[:BODY]).digest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path, nargs='?', default=SOURCE)
    parser.add_argument('output', type=Path, nargs='?', default=OUTPUT)
    parser.add_argument('--zig', type=Path, default=ZIG)
    args = parser.parse_args()
    if args.baseline.resolve() == args.output.resolve() or (
        args.output.exists() and args.baseline.samefile(args.output)
    ):
        parser.error('choose a separate output file')
    raw = args.baseline.read_bytes()
    image = bytearray(raw)
    check_base(raw)
    parts = linked(args.zig.resolve())
    install(image, parts)
    seal(image)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(image)
            tmp.close()
            name.replace(args.output)
        finally:
            name.unlink(missing_ok=True)
    for address, end in SLOTS.items():
        live = len(parts[address])
        offset = address - APP
        size = end - address
        different = sum(x != y for x, y in zip(raw[offset:offset+size], image[offset:offset+size]))
        print(f'[{address:08X},{end:08X})  file [{offset:06X},{offset+size:06X})'
              f'  live {live:3}  released {size-live:2}  changed {different:3}')
    print(f'{hashlib.sha256(image).hexdigest()}  {args.output}')


if __name__ == '__main__':
    main()
