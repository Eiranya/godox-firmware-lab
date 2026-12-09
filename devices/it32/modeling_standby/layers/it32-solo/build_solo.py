"""Build the solo preview against the exact ordinary yellow-frame release."""
import os
from pathlib import Path
import hashlib
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / 'iT32-V1.18-造型灯功率黄框验证/iT32_V1.18.bin'
OUTPUT = ROOT / 'iT32-V1.18-造型灯长按独亮验证/iT32_V1.18.bin'
PIN = '3f58e256f2651425ef4ea7809e8ef557ab3a108a576dc9956bf5d687c2dbdacc'
CODE = 0x0808f73c
SITES = {0x0808b0de:'742a', 0x0808b114:'4ff6ec40', 0x0808bc42:'fff754fa',
         0x0808bc5e:'00f02df9', 0x0808bc6a:'fd710025', 0x0808bdd2:'89f80260',
         0x0808bdf6:'002eeed1'}

def build():
    raw = BASE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == PIN
    image = bytearray(raw)
    zig = os.environ['IT32_ZIG']
    with tempfile.TemporaryDirectory() as tmp:
        elf = Path(tmp)/'solo.elf'
        subprocess.run([zig,'cc','-target','thumb-freestanding-eabi','-mcpu=cortex_m4+no_movt',
                        '-Oz','-ffreestanding','-fno-builtin','-fno-stack-protector',
                        '-fno-unwind-tables','-fno-asynchronous-unwind-tables','-Wall','-Wextra','-Werror',
                        '-nostdlib','-Wl,--no-gc-sections','-Wl,-T,solo.ld','-Wl,-e,touch_begin','solo.c','hooks.S','-o',elf], cwd=HERE, check=True)
        data = elf.read_bytes()
    offset, = struct.unpack_from('<I',data,32)
    stride, count = struct.unpack_from('<HH',data,46)
    seen=set()
    for i in range(count):
        _, kind, flags, address, pos, size, *_ = struct.unpack_from('<10I',data,offset+i*stride)
        if not flags & 2 or not size: continue
        assert kind==1 and not flags & 1 and address not in seen
        seen.add(address)
        expected = b'\xff'*size if address==CODE else bytes.fromhex(SITES[address])
        off=address-0x0800c000
        assert raw[off:off+size]==expected
        image[off:off+size]=data[pos:pos+size]
        if address==CODE: print('Code bytes:',size)
    assert seen==set(SITES)|{CODE} and image[0xa0000:]==raw[0xa0000:]
    image[0xe1000:0xe1010]=hashlib.md5(image[:0xe1000]).digest()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(image)
    print(hashlib.sha256(image).hexdigest(),OUTPUT)

if __name__=='__main__': build()
