"""Compose audited overlays on the manual-wake BIN. Only write a candidate after all preconditions hold."""
from hashlib import md5, sha256
from pathlib import Path
from struct import unpack_from, pack
from subprocess import run
from tempfile import TemporaryDirectory
import json, sys
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
WORK=ROOT.parent/'2026-12-08/gen/work'
PARENT=ROOT/'it32-auto-off/manual-wake/candidate/iT32_V1.18.bin'
OUTPUT=HERE/'candidate/iT32_V1.18.bin'
PIN='f4eb6127f04585160cf52db9c3c8a8a791489bd082c501519fa82400400c9e4a'
BASE,BODY=0x0800c000,0xe1000
sys.path.insert(0,str(ROOT/'it32-auto-off/drawer-touch'))
import importlib.util
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
branch=load('branchlib',ROOT/'it32-auto-off/drawer-touch/build.py').branch

def contents(elf):
    blob=elf.read_bytes(); shoff,=unpack_from('<I',blob,32); stride,n,ns=unpack_from('<HHH',blob,46)
    sections=[unpack_from('<10I',blob,shoff+i*stride) for i in range(n)]
    def data(s):return blob[s[4]:s[4]+s[5]]
    def string(b,i):return b[i:b.index(b'\0',i)].decode()
    names=data(sections[ns]); syms={}; loads={}
    for s in sections:
        if s[5] and s[2]&2:
            assert s[1]==1 and not s[2]&1;loads[s[3]]=data(s)
        if string(names,s[0])=='.symtab':
            symbols=data(s); strings=data(sections[s[6]])
            for i in range(0,s[5],s[9]):
                k,v,_,flags=unpack_from('<IIIB',symbols,i)
                if k and flags&15==2:syms[string(strings,k)]=v&~1
    return loads,syms

def ui(tmp):
    tmp=Path(tmp);elf=tmp/'page.elf'; src=ROOT/'it32-ui-work/src'; ui=HERE/'ui'; ld=tmp/'link.ld'; ld.write_text((ui/'page.ld').read_text()+(HERE/'storage/preset_api.ld').read_text())
    run([WORK/'toolchain/ziglang/zig','cc','-target','thumb-freestanding-eabi','-mcpu=cortex_m4','-Oz','-g','-ffunction-sections','-ffreestanding','-fno-builtin','-nostdlib','-Wl,--no-gc-sections','-Wl,-e,page_open',f'-Wl,-T,{ld}',f'-I{src}',ui/'page.c',src/'paint.c',ui/'font.S',ui/'action_font.S','-o',elf],check=True)
    loads,syms=contents(elf);assert list(loads)==[0x08090000]
    payload=loads[0x08090000]; hooks=[(0x08090000,b'\xff'*len(payload),payload), (0x0804b366,bytes.fromhex('4ff6d841'),bytes.fromhex('4ff6c841'))]
    for addr,old,name,link in [(0x080ab10c,'e1f728fc','page_touch',True),(0x0803b670,'50f063bb','page_encoder',False)]:hooks.append((addr,bytes.fromhex(old),branch(addr,syms[name],link)))
    return hooks,syms

def apply(data,patches):
    for addr,old,new in patches:
        off=addr-BASE
        assert len(new)==len(old)>0 and off>=0 and off+len(old)<=0xa0000
        assert data[off:off+len(old)]==old,hex(addr)
        data[off:off+len(new)]=new

def parent():
    p=PARENT.read_bytes();assert sha256(p).hexdigest()==PIN and len(p)==0xe1028 and md5(p[:BODY]).digest()==p[BODY:BODY+16];return p

def seal(data,p):
    assert data[0xa0000:]==p[0xa0000:]; data[BODY:BODY+16]=md5(data[:BODY]).digest();return sha256(data).hexdigest()

def build():
    p=parent(); data=bytearray(p)
    storage=load('preset_storage',HERE/'storage/overlay.py');storage.rebuild();storage.apply(data)
    with TemporaryDirectory() as tmp: patches,syms=ui(tmp)
    apply(data,patches)
    entry=load('preset_entry',HERE/'entry/hooks.py');entry_regions=entry.apply(data,syms['page_open'])
    digest=seal(data,p)
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(data)
    manifest=dict(base_sha256=PIN,sha256=digest,ui_bytes=len(patches[0][2]),storage_bytes=len(storage.manifest_sections()[0][2]),entry_bytes=entry_regions[entry.START],changed_application_bytes=sum(a!=b for a,b in zip(p[:0xa0000],data[:0xa0000])),ui_symbols=syms)
    (OUTPUT.parent/'build.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (OUTPUT.parent/'SHA256SUMS.txt').write_text(f'{digest}  {OUTPUT.name}\n')
    print(digest,OUTPUT)
if __name__=='__main__':build()
