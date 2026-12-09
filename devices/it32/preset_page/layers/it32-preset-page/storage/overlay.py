"""Checked f4eb6127 preset layer. apply(data) verifies all preimages before mutation."""
import argparse
from hashlib import md5, sha256
import json
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
FLASH = HERE.parents[1]
BASE = FLASH / 'it32-auto-off/manual-wake/candidate/iT32_V1.18.bin'
ZIG = FLASH.parent / '2026-12-08/gen/work/toolchain/ziglang/zig'
BUILD = HERE / 'build'
CANDIDATE = HERE / 'candidate/iT32_V1.18.bin'
MANIFEST = BUILD / 'patch.json'
PIN = 'f4eb6127f04585160cf52db9c3c8a8a791489bd082c501519fa82400400c9e4a'
APP, PAYLOAD, LIMIT = 0x0800c000, 0x08094000, 0x08097000
BODY, SIZE = 0xe1000, 0xe1028
SITES = {0x080239bc:'4ff0000c', 0x080a0734:'01700348', 0x080a0908:'2878a528',
         0x0808b31c:'02f0a1fd', 0x0808b348:'03f0c8be', 0x0809feae:'fef771ff', 0x080a85e4:'02f034fd'}


def manifest_sections():
    m = json.loads(MANIFEST.read_text())
    payload = (BUILD/'payload.bin').read_bytes()
    if sha256(payload).hexdigest() != m['payload_sha256'] or not 20 <= len(payload) <= LIMIT-PAYLOAD:
        raise ValueError('invalid preset payload')
    if m['base_sha256'] != PIN or set(m['hooks']) != {hex(a) for a in SITES}:
        raise ValueError('invalid preset manifest')
    result = [(PAYLOAD, bytes([255])*len(payload), payload)]
    for addr, expected in SITES.items():
        new = bytes.fromhex(m['hooks'][hex(addr)])
        if len(new) != 4:
            raise ValueError('invalid hook length')
        result.append((addr, bytes.fromhex(expected), new))
    return result


def apply(data: bytearray):
    """Overlay in place onto the pinned package or a disjoint sibling. Caller seals once."""
    if not isinstance(data, bytearray) or len(data) != SIZE:
        raise ValueError('expected an ordinary V1.18 complete package as bytearray')
    regions = manifest_sections()
    for addr, old, _ in regions:
        off = addr-APP
        if data[off:off+len(old)] != old:
            raise ValueError(f'preset preimage conflict at {addr:#010x}')
    for addr, _, new in regions:
        off = addr-APP
        data[off:off+len(new)] = new
    return data


def seal(data):
    data[BODY:BODY+16] = md5(data[:BODY]).digest()


def sections(elf):
    offset, = struct.unpack_from('<I', elf, 32)
    stride, count = struct.unpack_from('<HH', elf, 46)
    result = {}
    for i in range(count):
        _, kind, flags, addr, pos, size, *_ = struct.unpack_from('<10I', elf, offset+i*stride)
        if flags & 2 and size:
            if kind != 1 or flags & 1 or addr in result:
                raise ValueError(f'unexpected allocatable section {addr:#x}')
            result[addr] = elf[pos:pos+size]
    if result.keys() != SITES.keys() | {PAYLOAD}:
        raise ValueError('unexpected linked addresses')
    return result


def rebuild():
    if sha256(BASE.read_bytes()).hexdigest() != PIN:
        raise ValueError('wrong baseline')
    BUILD.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=BUILD) as tmp:
        tmp = Path(tmp)
        env = dict(os.environ, TMPDIR=str(tmp), ZIG_GLOBAL_CACHE_DIR=str(tmp/'global'),
                   ZIG_LOCAL_CACHE_DIR=str(tmp/'local'), CLANG_MODULE_CACHE_PATH=str(tmp/'modules'))
        elf = tmp/'storage.elf'
        subprocess.run([ZIG, 'cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_m4',
                        '-Oz','-ffreestanding','-fno-builtin','-fno-stack-protector',
                        '-fno-unwind-tables','-fno-asynchronous-unwind-tables','-nostdlib',
                        '-Wall','-Wextra','-Werror','-Wl,--no-gc-sections','-Wl,-e,preset_fields','-Wl,-T,'+str(HERE/'storage.ld'),
                        HERE/'entries.S', HERE/'storage.c', HERE/'live.c', '-o',elf],
                       check=True,cwd=tmp,env=env)
        sect = sections(elf.read_bytes())
        payload = sect.pop(PAYLOAD)
        m = dict(base_sha256=PIN, payload_start=hex(PAYLOAD), payload_end=hex(PAYLOAD+len(payload)),
                 payload_sha256=sha256(payload).hexdigest(),
                 hooks={hex(k):v.hex() for k,v in sorted(sect.items())})
        (tmp/'payload.bin').write_bytes(payload)
        (tmp/'patch.json').write_text(json.dumps(m,indent=2)+'\n')
        for f in ('payload.bin','patch.json'):
            (tmp/f).replace(BUILD/f)
    return m


def package(source=BASE, out=CANDIDATE):
    if not out.resolve().is_relative_to(HERE) or out.resolve()==source.resolve():
        raise ValueError('choose a separate output inside storage/')
    image = bytearray(source.read_bytes())
    if md5(image[:BODY]).digest() != image[BODY:BODY+16]:
        raise ValueError('input package MD5 mismatch')
    apply(image)
    seal(image)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(image)
    print(sha256(image).hexdigest(), out)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rebuild', action='store_true',help='recompile local source and regenerate the overlay')
    p.add_argument('--base',type=Path,default=BASE)
    p.add_argument('--out',type=Path,default=CANDIDATE)
    a = p.parse_args()
    if a.rebuild or not MANIFEST.exists():
        print(json.dumps(rebuild(), indent=2))
    package(a.base,a.out)
