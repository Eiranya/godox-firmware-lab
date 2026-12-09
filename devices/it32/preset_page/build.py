"""Rebuild the preset candidate from the published modeling/standby baseline."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
NAME = 'iT32_V1.18.bin'
BASE = '975156c1239435c35c649532cd3427c63996a7275cc7832a38dc08911ac8801d'
CANDIDATE = '5224dc87280c61d3552e1e2ce20cbc498bfaea83e9aaf84a3208d46da1aa2185'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--zig', default='zig')
    args = parser.parse_args()
    if args.baseline.resolve() == args.output.resolve():
        parser.error('choose a separate output file')
    if hashlib.sha256(args.baseline.read_bytes()).hexdigest() != BASE:
        parser.error('expected the modeling/standby baseline ' + BASE)
    zig = shutil.which(args.zig)
    if not zig:
        parser.error('supply the Zig 0.16.0 executable with --zig')
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / 'flash'
        shutil.copytree(HERE / 'layers', work)
        compiler = work.parent / '2026-12-08/gen/work/toolchain/ziglang/zig'
        compiler.parent.mkdir(parents=True)
        compiler.symlink_to(Path(zig).resolve())
        base = work / 'releases/iT32-V1.18-造型灯手势与待机修复-20261209' / NAME
        base.parent.mkdir(parents=True)
        shutil.copyfile(args.baseline, base)
        for layer in ('timeout-relight', 'drawer-touch', 'notification-policy', 'manual-wake'):
            subprocess.run([sys.executable, '-EB', work / 'it32-auto-off' / layer / 'build.py'], check=True)
        page = work / 'it32-preset-page'
        subprocess.run([sys.executable, '-EB', page / 'build.py'], check=True)
        result = (page / 'candidate' / NAME).read_bytes()
        if hashlib.sha256(result).hexdigest() != CANDIDATE:
            raise ValueError('candidate digest mismatch')
        args.output.write_bytes(result)
        print(CANDIDATE, args.output)


if __name__ == '__main__':
    main()
