"""Build and export the model-radio overlay on the sealed 7c966723 package."""
import argparse
from hashlib import md5, sha256
import json
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
FLASH = HERE.parent
WORK = FLASH.parent / '2026-12-08/gen/work'
BASE = FLASH / 'iT32-V1.18-无线与造型灯记忆验证/iT32_V1.18.bin'
PIN = '7c9667235c2989f2f7af5527c75b3c01f6041fd1a130d0d2f8acb7fef11e9a3f'
ZIG = WORK / 'toolchain/ziglang/zig'
CANDIDATE = HERE / 'candidate/iT32_V1.18.bin'
MANIFEST = HERE / 'candidate/overlay.json'
APP, X5, BODY, SIZE = 0x0800c000, 0xa0000, 0xe1000, 0xe1028
SLOTS = {
    0x0808b31c: 0x0808b320, 0x0808b41c: 0x0808b420, 0x0808b514: 0x0808b518,
    0x0808b658: 0x0808b67c, 0x0808de54: 0x0808debc,
}


def check_base(data):
    if (len(data) != SIZE or sha256(data).hexdigest() != PIN or
            md5(data[:BODY]).digest() != data[BODY:BODY+16]):
        raise ValueError('expected the complete 7c966723 ordinary iT32 package')


def linked(zig, tmp):
    elf = tmp / 'lazy.elf'
    env = dict(os.environ, TMPDIR=str(tmp), ZIG_GLOBAL_CACHE_DIR=str(tmp/'global'),
               ZIG_LOCAL_CACHE_DIR=str(tmp/'local'), CLANG_MODULE_CACHE_PATH=str(tmp/'modules'))
    subprocess.run([zig, 'cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_m4',
                    '-nostdlib', '-Wl,--build-id=none', '-Wl,-e,park', '-Wl,-T,'+str(HERE/'lazy.ld'),
                    HERE/'lazy.S', '-o', elf], cwd=tmp, env=env, check=True)
    data = elf.read_bytes()
    start, = struct.unpack_from('<I', data, 32)
    stride, count = struct.unpack_from('<HH', data, 46)
    parts = {}
    for i in range(count):
        _, kind, flags, address, offset, length, *_ = struct.unpack_from('<10I', data, start+i*stride)
        if flags & 2 and length:
            if (kind != 1 or flags & 1 or address in parts or
                    address + length > SLOTS.get(address, 0)):
                raise ValueError(f'unexpected linked section at {address:#010x}')
            parts[address] = data[offset:offset+length]
    if parts.keys() != SLOTS.keys():
        raise ValueError('missing a linked section')
    return parts


def make_manifest(base, parts):
    check_base(base)
    hunks = []
    for address, end in SLOTS.items():
        lo, hi = address - APP, end - APP
        hunks.append(dict(address=address, end=end, offset=lo, live=len(parts[address]),
                          before=base[lo:hi].hex(), after=parts[address].ljust(hi-lo, b'\xff').hex()))
    return dict(base_sha256=PIN, address_base=APP, hunks=hunks)


def apply_layer(image, base, manifest):
    """Install declared application ranges on a working copy; caller seals once after merging."""
    check_base(base)
    if (not isinstance(image, bytearray) or len(image) != SIZE or
            manifest['base_sha256'] != PIN or manifest['address_base'] != APP):
        raise ValueError('incompatible merge input')
    hunks = manifest['hunks']
    if [(h['address'], h['end']) for h in hunks] != list(SLOTS.items()):
        raise ValueError('unexpected coverage')
    replacements = []
    for h in hunks:
        lo, hi = h['address'] - APP, h['end'] - APP
        old, new = bytes.fromhex(h['before']), bytes.fromhex(h['after'])
        if h['offset'] != lo or len(new) != hi-lo or old != base[lo:hi] or image[lo:hi] != old:
            raise ValueError(f'preimage or overlap at {h["address"]:#010x}')
        replacements.append((lo, hi, new))
    for lo, hi, new in replacements:
        image[lo:hi] = new


def seal(image):
    image[BODY:BODY+16] = md5(memoryview(image)[:BODY]).digest()


def build(source=BASE, output=CANDIDATE, manifest_path=MANIFEST, zig=ZIG):
    if source.resolve() in (output.resolve(), manifest_path.resolve()) or output.resolve() == manifest_path.resolve():
        raise ValueError('choose distinct input, output and manifest paths')
    base = source.read_bytes()
    check_base(base)
    for path in (output, manifest_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=HERE) as directory:
        tmp = Path(directory)
        parts = linked(zig.resolve(), tmp)
        manifest = make_manifest(base, parts)
        image = bytearray(base)
        apply_layer(image, base, manifest)
        seal(image)
        manifest['candidate_sha256'] = sha256(image).hexdigest()
        artifact, description = tmp/'image.bin', tmp/'overlay.json'
        artifact.write_bytes(image)
        description.write_text(json.dumps(manifest, indent=2)+'\n')
        artifact.replace(output)
        description.replace(manifest_path)
    for h in manifest['hunks']:
        print(f'[{h["address"]:08X},{h["end"]:08X}) offset {h["offset"]:06X}, live {h["live"]} B')
    print(manifest['candidate_sha256'], output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=BASE)
    parser.add_argument('--out', type=Path, default=CANDIDATE)
    parser.add_argument('--manifest', type=Path, default=MANIFEST)
    parser.add_argument('--zig', type=Path, default=ZIG)
    args = parser.parse_args()
    build(args.base, args.out, args.manifest, args.zig)
