"""Merge independently built layers against the previous ordinary iT32 V1.18 test release."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
EXPECTED = 'ce337c5dcf193bffb5cebb07eebff469286819a96628b083ba1006f29f57d192'
APP = 0x0800c000
X5 = 0xa0000
BODY = 0xe1000
FILENAME = 'iT32_V1.18.bin'


def run_overlay(script, source, output):
    # Each layer may import adjacent helpers with the same names as another layer.
    program = '''
from pathlib import Path
import runpy,sys
script, source, output = map(Path, sys.argv[1:])
sys.path.insert(0,str(script.parent))
image = bytearray(source.read_bytes())
runpy.run_path(str(script))['apply'](image)
output.write_bytes(image)
'''
    subprocess.run([sys.executable,'-B','-c',program,script.resolve(),source.resolve(),output], check=True)
    return output.read_bytes()


def merge(source, layers, output):
    base = source.read_bytes()
    if hashlib.sha256(base).hexdigest() != EXPECTED:
        raise ValueError('input must be the ce337c5d iT32 release')
    if len(base)!=BODY+40 or hashlib.md5(base[:BODY]).digest()!=base[BODY:BODY+16]:
        raise ValueError('bad input container')
    image = bytearray(base)
    touched = set()
    info = []
    with tempfile.TemporaryDirectory() as tmp:
        for path in layers:
            data = run_overlay(path,source,Path(tmp)/'layer.bin') if path.suffix=='.py' else path.read_bytes()
            if len(data)!=len(base) or data[X5:BODY]!=base[X5:BODY] or data[BODY+16:]!=base[BODY+16:]:
                raise ValueError(f'{path} changes package boundaries or the X5 segment')
            changes = [i for i in range(X5) if base[i]!=data[i]]
            if not changes or not touched.isdisjoint(changes):
                raise ValueError(f'{path} is empty or overlaps a preceding layer')
            for i in changes:
                image[i]=data[i]
            touched.update(changes)
            info.append({'layer':str(path.parent.name+'/'+path.name),'changed_bytes':len(changes)})
    image[BODY:BODY+16] = hashlib.md5(image[:BODY]).digest()
    digest = hashlib.sha256(image).hexdigest()
    window = slice(0x0808db6c-APP,0x08097858-APP)
    def tail(data):
        return len(data[window])-len(data[window].rstrip(b'\xff'))
    summary = dict(base_sha256=EXPECTED,sha256=digest,body_md5=image[BODY:BODY+16].hex(),
                   package_bytes=len(image),layers=info,base_contiguous_ff=tail(base),candidate_contiguous_ff=tail(image))
    output.mkdir(parents=True,exist_ok=True)
    out = output/FILENAME
    if out.resolve()==source.resolve():
        raise ValueError('refusing to overwrite the input')
    out.write_bytes(image)
    (output/'SHA256SUMS.txt').write_text(f'{digest}  {FILENAME}\n')
    (output/'build.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('layers',nargs='+',type=Path,help='overlay.py with apply(bytearray), or a single-layer candidate BIN')
    a=p.parse_args()
    merge(a.source,a.layers,a.output)
