"""Rebuild the standard iT32 V1.18 modeling/standby release in a temporary tree."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
STOCK = '34667d1b2b9dabad7b368cd8c711ad56520b327eddf34e76273cef9985705dc2'
BASE = 'ce337c5dcf193bffb5cebb07eebff469286819a96628b083ba1006f29f57d192'
RELEASE = '975156c1239435c35c649532cd3427c63996a7275cc7832a38dc08911ac8801d'
NAME = 'iT32_V1.18.bin'


def verify(data, expected):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f'Expected SHA-256 {expected}')
    return data


def build(root, stock, zig):
    shutil.copytree(HERE / 'layers', root)
    env = dict(os.environ, IT32_ZIG=str(zig))
    env.pop('PYTHONOPTIMIZE', None)

    def run(script, *args):
        subprocess.run([sys.executable, '-B', root / script, *args], cwd=root, env=env, check=True)

    def image(stage):
        return root / ('iT32-V1.18-' + stage) / NAME

    delta = zlib.decompress((HERE / 'legacy-base.xor.z').read_bytes())
    baseline = root / 'legacy.bin'
    baseline.write_bytes(verify(bytes(a ^ b for a, b in zip(stock, delta)), BASE))
    ui = root / 'it32-ui-work'
    run('it32-ui-work/rebuild.py', '--zig', zig, '--out', ui)
    run('it32-rf-work/check_asm.py', zig)
    run('it32-integration/display/build.py', zig)
    idle = image('空闲与界面优化')
    run('it32-integration/merge.py', baseline, idle.parent, root / 'it32-rf-work/overlay.py',
        ui / 'overlay.py', root / 'it32-integration/display/overlay.py')
    shallow = image('主控浅睡验证')
    run('it32-master-idle/build.py', idle, shallow, '--zig', zig)
    radio, memory = root / 'radio.bin', root / 'memory.bin'
    run('it32-rf-next/overlay.py', shallow, radio, '--zig', zig)
    run('it32-remember/build.py', '--base', shallow, '--out', memory, '--zig', zig)
    combined = image('无线与造型灯记忆验证')
    run('it32-next-integration/build.py', combined, radio, memory, '--zig', zig)
    lazy = root / 'lazy.bin'
    run('it32-lazy-radio/build.py', '--base', combined, '--out', lazy, '--manifest', root / 'lazy.json', '--zig', zig)
    payload = root / 'frame.bin'
    run('it32-model-frame/rebuild.py', '--zig', zig, '--emit', payload)
    import runpy
    if payload.read_bytes() != runpy.run_path(str(root / 'it32-model-frame/overlay.py'))['PAYLOAD']:
        raise ValueError('frame assembly differs from overlay')
    run('it32-gesture-return/merge_release.py', lazy, image('造型灯功率黄框验证'))
    run('it32-solo/build_solo.py')
    run('it32-auto-off/unified/build.py')
    run('it32-level-touch/build.py', '--expanded')
    run('it32-auto-off/dark-standby/build.py')
    return verify((root / 'it32-auto-off/dark-standby/candidate' / NAME).read_bytes(), RELEASE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--zig', default='zig')
    args = parser.parse_args()
    compiler = shutil.which(args.zig)
    if not compiler:
        parser.error('Zig 0.16.0 required')
    if args.output.exists():
        parser.error('choose a new output file')
    stock = verify(args.stock.read_bytes(), STOCK)
    with tempfile.TemporaryDirectory() as tmp:
        data = build(Path(tmp) / 'layers', stock, Path(compiler).resolve())
    with args.output.open('xb') as f:
        f.write(data)
    print(RELEASE, args.output)


if __name__ == '__main__':
    main()
