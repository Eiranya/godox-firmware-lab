"""Link the Cortex-M4 source and reproduce the packed three-section payload."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ZIG = HERE.parents[1] / '2026-12-08/gen/work/toolchain/ziglang/zig'
SITES = (0x0808bf38, 0x0808c88c, 0x0808f6d4)


def compile_payload(zig):
    with TemporaryDirectory(dir=HERE) as tmp:
        temp = Path(tmp)
        env = dict(os.environ, TMPDIR=tmp, ZIG_GLOBAL_CACHE_DIR=str(temp/'global'),
                   ZIG_LOCAL_CACHE_DIR=str(temp/'local'), CLANG_MODULE_CACHE_PATH=str(temp/'modules'))
        elf_path = temp / 'frame.elf'
        subprocess.run([zig, 'cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_m4',
                        '-nostdlib', '-Wl,--no-gc-sections', '-Wl,-e,draw_site',
                        '-Wl,-T,' + str(HERE/'src/frame.ld'), HERE/'src/frame.S', '-o', elf_path],
                       check=True, cwd=temp, env=env)
        elf = elf_path.read_bytes()
    position, = struct.unpack_from('<I', elf, 32)
    stride, count = struct.unpack_from('<HH', elf, 46)
    parts = {}
    for i in range(count):
        _, kind, flags, address, file_offset, length, *_ = struct.unpack_from(
            '<10I', elf, position + i*stride)
        if flags & 2 and length:
            if kind != 1 or flags != 6 or address not in SITES or address in parts:
                raise ValueError(f'unexpected allocated section at {address:#010x}')
            parts[address] = elf[file_offset:file_offset + length]
    if set(parts) != set(SITES):
        raise ValueError('missing linked section')
    return b''.join(parts[site] for site in SITES)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--zig', type=Path, default=ZIG)
    p.add_argument('--emit', type=Path, help='write rebuilt payload for inspection')
    args = p.parse_args()
    payload = compile_payload(args.zig.resolve())
    if args.emit:
        args.emit.write_bytes(payload)
    else:
        from overlay import PAYLOAD
        if payload != PAYLOAD or payload != (HERE/'payload/frame.bin').read_bytes():
            raise SystemExit('linked payload differs from frozen release')
    print(f'{sha256(payload).hexdigest()}  frame.bin  ({len(payload)} bytes)')
