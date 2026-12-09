"""Build the two independent layers from source, verify ownership, merge and seal."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from build import APP, BODY, FLASH, HERE, PIN, SOURCE, WORK, X5, build, valid


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(data): return hashlib.sha256(data).hexdigest()


def check_slots(parts):
    claimed=sorted((start,end,name) for name,ranges in parts.items() for start,end in ranges)
    for start,end,_ in claimed:
        assert APP<=start<end<=APP+X5
    for a,b in zip(claimed,claimed[1:]):
        if a[1]>b[0]: raise ValueError(f'overlap {a} {b}')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--verify',type=Path,help='require this SHA-256 manifest')
    args=parser.parse_args()
    if not __debug__: raise SystemExit('enable assertions')
    if args.output.resolve()==SOURCE.resolve(): raise ValueError('output must be separate')
    radio=load('radio_layer',FLASH/'it32-rf-next/overlay.py')
    memory=load('memory_layer',FLASH/'it32-remember/build.py')
    regions={'touch':[(0x0808b88c,0x0808b9b8)], 'encoder':[(0x08014384,0x080143aa)],
             'radio':list(radio.SLOTS.items()),
             'memory':[(start,start+len(bytes.fromhex(pre))) for start,pre in memory.SITES.items()] + [(memory.PAYLOAD,memory.LIMIT)]}
    check_slots(regions)
    base=SOURCE.read_bytes()
    manifest={'baseline':digest(base)}
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        rf_file,mem_file,merged=(tmp/s for s in ('rf.bin','memory.bin','merged.bin'))
        subprocess.run([sys.executable,radio.__file__,SOURCE,rf_file],check=True)
        subprocess.run([sys.executable,memory.__file__,'--out',mem_file],check=True)
        for name,path in [('radio',rf_file),('memory',mem_file)]:
            raw=path.read_bytes()
            assert valid(raw)
            claimed=bytearray(X5)
            for start,end in regions[name]: claimed[start-APP:end-APP]=b'\x01'*(end-start)
            assert all(a==b or owned for a,b,owned in zip(base,raw,claimed)),name
            manifest[name]=digest(raw)
        build(merged,[rf_file,mem_file],WORK/'toolchain/ziglang/zig')
        data=merged.read_bytes()
        assert valid(data) and base[X5:BODY]==data[X5:BODY] and base[BODY+16:]==data[BODY+16:]
        manifest['merged']=digest(data)
        if args.verify and manifest!=json.loads(args.verify.read_text()): raise ValueError('release digest mismatch')
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_bytes(data)
        print(json.dumps(manifest,indent=2))

if __name__=='__main__': main()
