"""Build the manual-only display wake overlay from the pinned notification candidate."""
from hashlib import md5, sha256
from pathlib import Path
from struct import unpack_from
from subprocess import run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / 'notification-policy/candidate/iT32_V1.18.bin'
OUTPUT = HERE / 'candidate/iT32_V1.18.bin'
PIN = '50cc113b7eba3fa37a4a3d3589bbafcbfecd82f058118efd9d61a5ae1b376d43'
BASE, BODY, GUARD = 0x0800c000, 0xe1000, 0x0808fbc0
SITES = {
    'blank_site': (0x0800d360, '00210171'), 'key_site': (0x0801e206,'41f02001'),
    'dial_site': (0x080144bc,'42f02002'), 'touch_site': (0x08016aa2,'41f02001'),
    'touch_filter_site': (0x08016a8a,'18f0adf9'), 'consumer_site': (0x0802f1bc,'1cbf0178'),
    'lcd_site': (0x080156a0,'10b52920'), 'pwm_site': (0x0801e550,'01494863'),
}
TARGETS = dict(blank_resume=0x0800d364, key_resume=0x0801e20a, dial_resume=0x080144c0,
    touch_resume=0x08016aa6, touch_ack=0x08016ac2, touch_filter_resume=0x08016a8e,
    oem_activity=0x0802ede8, display_tick=0x0802f206, display_accept=0x0802f1c6, lcd_resume=0x080156a4)

def build():
    parent = PARENT.read_bytes()
    assert sha256(parent).hexdigest()==PIN and md5(parent[:BODY]).digest()==parent[BODY:BODY+16]
    image = bytearray(parent)
    sections = {name: addr for name,(addr,old) in SITES.items()} | {'guard':GUARD}
    layout = 'SECTIONS {\n' + ''.join(f'.{name} 0x{addr:x} : {{ *(.{name}) }}\n' for name,addr in sorted(sections.items(),key=lambda x:x[1])) + '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) }\n}\n'
    layout += ''.join(f'{name} = 0x{addr|1:x};\n' for name,addr in TARGETS.items())
    zig = HERE.parents[2]/'2026-12-08/gen/work/toolchain/ziglang/zig'
    with TemporaryDirectory() as tmp:
        folder=Path(tmp); script=folder/'layout.ld'; elf=folder/'guard.elf'
        script.write_text(layout)
        run([zig,'cc','-target','thumb-freestanding-eabi','-mcpu=cortex_m4','-nostdlib','-Wl,--no-gc-sections',f'-Wl,-T,{script}','-Wl,-e,0x0808fbc0',HERE/'guard.S','-o',elf],check=True)
        blob=elf.read_bytes()
    shoff,=unpack_from('<I',blob,32); stride,count=unpack_from('<HH',blob,46)
    originals={addr:bytes.fromhex(old) for addr,old in SITES.values()}
    seen=set()
    for i in range(count):
        _,kind,flags,addr,pos,size,*_=unpack_from('<10I',blob,shoff+i*stride)
        if not flags&2 or not size: continue
        assert kind==1 and not flags&1 and addr in sections.values() and addr not in seen
        seen.add(addr); offset=addr-BASE
        old=originals.get(addr,b'\xff'*size)
        assert len(old)==size and parent[offset:offset+size]==old and (addr!=GUARD or size<=512)
        image[offset:offset+size]=blob[pos:pos+size]
    assert seen==set(sections.values())
    # On a STOP resume retain the incoming dark bit; a lit entry still restores normally.
    offset=0x0802f03e-BASE
    assert parent[offset:offset+4]==bytes.fromhex('21f01001')
    image[offset:offset+4]=bytes.fromhex('00bf00bf')
    assert image[0xa0000:]==parent[0xa0000:]
    image[BODY:BODY+16]=md5(image[:BODY]).digest()
    OUTPUT.parent.mkdir(exist_ok=True); OUTPUT.write_bytes(image)
    print(sha256(image).hexdigest())

if __name__=='__main__': build()
