"""Build a standalone ordinary iT32 V1.18 brightness-memory candidate."""
import argparse
import hashlib
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'iT32-V1.18-主控浅睡验证/iT32_V1.18.bin'
CANDIDATE = HERE / 'candidate/iT32_V1.18.bin'
TOOLCHAIN = HERE.parents[1] / '2026-12-08/gen/work/toolchain'
BASE_HASH = 'b9e1d2eff21c6a55c8d62c7ac9c0e1ebcac1fb9d3277aea5b40896bdc6084c1e'
APP, X5, BODY, SIZE = 0x0800c000, 0xa0000, 0xe1000, 0xe1028
PAYLOAD, LIMIT = 0x0808eed4, 0x0808f6d4
SITES = {
    0x0801e19c: '12f030f9', 0x08028378: '00f01ebb',
    0x0804b366: '4ff61051', 0x08055db2: 'd9f741f8',
    0x0808b348: 'fff7e4be',
    0x0808ba94: 'e8780fe0', 0x0808bcdc: '0025ff20',
    0x080a8332: '2de9f04f', 0x080a85f4: 'f0b581b0',
    0x080a867a: '02f0e9fc',
}


def sections(elf):
    offset, = struct.unpack_from('<I', elf, 32)
    stride, count = struct.unpack_from('<HH', elf, 46)
    result = {}
    for idx in range(count):
        _, kind, flags, address, pos, length, *_ = struct.unpack_from(
            '<10I', elf, offset + idx * stride)
        if flags & 2 and length:
            if kind != 1 or flags & 1 or address in result:
                raise ValueError(f'unexpected linked section at {address:#010x}')
            result[address] = elf[pos:pos + length]
    if result.keys() != SITES.keys() | {PAYLOAD}:
        raise ValueError(f'unexpected allocated sections: {sorted(map(hex, result))}')
    return result


def build(source, output, zig):
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != BASE_HASH or len(raw) != SIZE:
        raise ValueError('expected the complete b9e1 shallow-sleep package')
    if source.resolve() == output.resolve():
        raise ValueError('choose a separate output file')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        tmp = Path(temp).resolve()
        env = dict(os.environ, TMPDIR=str(tmp), ZIG_GLOBAL_CACHE_DIR=str(tmp/'global'),
                   ZIG_LOCAL_CACHE_DIR=str(tmp/'local'), CLANG_MODULE_CACHE_PATH=str(tmp/'modules'))
        elf = tmp/'remember.elf'
        subprocess.run([zig, 'cc', '-target', 'thumb-freestanding-eabi',
                        '-mcpu=cortex_m4+no_movt', '-Oz', '-ffreestanding', '-fno-builtin',
                        '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
                        '-Wall', '-Wextra', '-Werror', '-nostdlib', '-Wl,--no-gc-sections',
                        '-Wl,-e,load_preferences',
                        '-Wl,-T,' + str(HERE/'remember.ld'), HERE/'hooks.S', HERE/'remember.c',
                        '-o', elf], cwd=tmp, env=env, check=True)
        patches = sections(elf.read_bytes())
        image = bytearray(raw)
        for address, data in patches.items():
            start = address - APP
            if address == PAYLOAD:
                if address + len(data) > LIMIT:
                    raise ValueError('payload exceeds remember allocation')
                expected = b'\xff' * len(data)
            else:
                expected = bytes.fromhex(SITES[address])
            if len(data) != len(expected) or raw[start:start + len(data)] != expected:
                raise ValueError(f'preimage or size mismatch at {address:#010x}')
            image[start:start + len(data)] = data
        if raw[X5:] != image[X5:]:
            raise ValueError('X5 or footer changed')
        image[BODY:BODY + 16] = hashlib.md5(image[:BODY]).digest()
        artifact = tmp/'iT32_V1.18.bin'
        artifact.write_bytes(image)
        artifact.replace(output)
    print(f'{hashlib.sha256(image).hexdigest()}  {output}')
    print(f'{len(patches[PAYLOAD])} B payload at {PAYLOAD:#010x}, {len(SITES)} four-byte hooks')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', default=BASE, type=Path)
    p.add_argument('--out', default=CANDIDATE, type=Path)
    p.add_argument('--zig', default=TOOLCHAIN/'ziglang/zig', type=Path)
    args = p.parse_args()
    build(args.base, args.out, args.zig.resolve())
