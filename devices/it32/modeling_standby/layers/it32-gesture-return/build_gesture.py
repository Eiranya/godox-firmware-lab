"""Build the scene-11 gesture map into its original dispatch table and cases."""
import argparse
import hashlib
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'it32-next-integration'))
from build import APP, BODY, WORK, assemble, valid

BASE = ROOT / 'iT32-V1.18-无线与造型灯记忆验证/iT32_V1.18.bin'
PIN = '7c9667235c2989f2f7af5527c75b3c01f6041fd1a130d0d2f8acb7fef11e9a3f'
START, END = 0x0808bf46, 0x0808bf80


def apply(data):
    base = BASE.read_bytes()
    if hashlib.sha256(base).hexdigest() != PIN or not valid(data):
        raise ValueError('unexpected reference or invalid input package')
    zig = os.environ['IT32_ZIG']
    out = bytearray(data)
    for addr, overlay in assemble(zig, HERE, 'gesture', 'gesture_table', {START: END - START, 0x0808d090: 64}):
        region = slice(addr - APP, addr - APP + len(overlay))
        if data[region] != base[region] or (addr != START and base[region] != b"\xff" * len(overlay)):
            raise ValueError('incompatible gesture overlay region')
        out[region] = overlay
    out[BODY:BODY + 16] = hashlib.md5(out[:BODY]).digest()
    return bytes(out)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('output', type=Path)
    p.add_argument('--radio', type=Path, help='compatible RF overlay over the pinned input')
    args = p.parse_args()
    source = args.radio or BASE
    if args.output.resolve() in {BASE.resolve(), source.resolve()}:
        p.error('choose a separate output')
    image = apply(source.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(image)
    print(hashlib.sha256(image).hexdigest(), args.output)
