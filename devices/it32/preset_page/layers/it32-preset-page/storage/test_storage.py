"""Run f4eb6127 Cortex-M instructions with the local NOR, LVGL and SPI fixtures."""
import argparse
from hashlib import md5, sha256
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import overlay as layer
sys.path.insert(0,str(layer.FLASH/'it32-remember'))
from storage_fixture import (CACHE, CLOCK, CURSOR, Device, ERASED, FIRST, KEY, MODEL,
                             NATIVE, SECTOR, d3, fnv, record, sector_with)
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP

FIELDS,SAVE,APPLY,DELETE,CLEAR=range(0x08094000,0x08094011,4)
LOAD,COMMIT,PRESERVE,FACTORY,LEGACY=0x080a8332,0x0809fe5c,0x080a85d8,0x080a8678,0x0809fca4
PRESETS,ZOOM,EXTRA=0x1000fde0,0x1000fd80,0x1000ffa0
MODE,POWER,FEC,MIRROR=0x20000afa,0x1000ff20,0x20000b26,0x1000ffc0
V1,V2=0x53540100,0x53540200
SCRATCH=0x20022000
READ_STEP=0x080a360e


def image_check(image):
    base=layer.BASE.read_bytes()
    assert sha256(base).hexdigest()==layer.PIN
    assert len(image)==len(base) and md5(image[:layer.BODY]).digest()==image[layer.BODY:layer.BODY+16]
    assert image[0xa0000:layer.BODY]==base[0xa0000:layer.BODY] and image[layer.BODY+16:]==base[layer.BODY+16:]
    delta=layer.manifest_sections()
    solo=bytearray(base)
    layer.apply(solo)
    layer.seal(solo)
    assert solo==layer.CANDIDATE.read_bytes()
    for addr,before,after in delta:
        off=addr-layer.APP
        assert image[off:off+len(after)]==after
        sibling=bytearray(base)
        sibling[off+len(before)-1]^=1
        snapshot=bytes(sibling)
        try:
            layer.apply(sibling)
        except ValueError:
            pass
        else:
            raise AssertionError(f'missed conflict at {addr:x}')
        assert sibling==snapshot
    print(f'PASS overlay, all {len(delta)} preimage collisions leave input byte-identical, X5/footer, container, standalone reconstruction')


def dev(image,sector=ERASED,ui=False,mount=1,restore=False):
    # The independent page reserves its 16 B by lowering the existing pool.
    hook=image[0x0804b366-layer.APP:0x0804b36a-layer.APP]
    ends={bytes.fromhex('4ff6d841'):CACHE,bytes.fromhex('4ff6c841'):CACHE-16}
    # movw r1 encoding is checked along with the actual allocator arguments.
    baseline=layer.BASE.read_bytes()
    standard=baseline[0x0804b366-layer.APP:0x0804b36a-layer.APP]
    pool=CACHE if hook==standard else ends.get(hook,CACHE-16)
    d=Device(image,sector,mount=3 if mount else 1,ui=ui,restore_oem=restore,pool_end=pool)
    if not ui:
        for a,v in ((0x200000bc,3 if mount else 1),(0x200000c9,mount),(0x20000828,3),
                    (0x20000829,5),(0x2000082b,17),(0x20000af9,1)):
            d.put(a,v)
        d.put(ZOOM+34,100)
    return d


def data(d,addr,n):
    return bytes(d.u.mem_read(addr,n))


def key(d):
    return sum(d.get(a)<<(8*i) for i,a in enumerate((0x20000829,0x2000082b,0x200000bc,0x200000c9)))


def stage(d,n):
    mount=d.get(0x200000c9)
    for i in range(5):
        d.put(MODE+i,(n+i)%3 if i!=mount+3 or not mount else 1+n%2)
        d.put(MIRROR+6*i,d.get(MODE+i))
        d.put(POWER+i,20+(n*7+i)%79)
        d.put(FEC+i,(n+i)*3%37)
    for i in range(12):
        d.put(EXTRA+2*i,1+((n+i)&1))
        d.put(EXTRA+2*i+1,19+(n*5+i)%79)
    managed=(0x536d^(0x1111*n))&65535
    d.put(ZOOM+32,managed,2)
    for i in range(16):
        d.put(ZOOM+i,(i+n)%10 if managed>>i&1 else 0)
        d.put(ZOOM+16+i,0)
        d.put(MODEL+40+i,(i+n)%3)
        d.put(MODEL+56+i,0 if i%5==n%5 else 10+(n*7+i*13)%91)
    d.put(MODEL,key(d),4)
    d.put(MODEL+104,2)
    d.put(0x20000ae8,n%2)
    d.put(0x20000ae9,n%10)
    d.put(0x2000153d,n%2)


def banks(d):
    n=4+d.get(0x200000c9)
    return ((data(d,MODE,n),data(d,POWER,n),data(d,FEC,n),tuple(d.get(MIRROR+6*i) for i in range(n)),data(d,EXTRA,24)),
            (d.get(ZOOM+32,2),data(d,ZOOM,16),data(d,ZOOM+16,16)),
            (data(d,MODEL+40,32),data(d,0x20000ae8,2) if n==5 else b''))


def masks_and_saves(image):
    for mount in (0,1):
        d=dev(image,mount=mount)
        expected={}
        for slot,mask in enumerate([1,2,3,4,5,6,7,7]):
            stage(d,slot+1); expected[slot]=banks(d)
            assert d.call(SAVE,slot,mask)==0
            assert d.call(FIELDS,slot)==mask
            ops=len(d.ops)
            assert d.call(SAVE,slot,mask)==0 and len(d.ops)==ops
        state=d.sector()
        assert d.get(CURSOR)==11 and all(op[0]=='word' for op in d.ops)
        for slot,mask in enumerate([1,2,3,4,5,6,7,7]):
            boot=dev(image,state,mount=mount)
            stage(boot,19); initial=banks(boot)
            assert boot.call(FIELDS,slot)==mask and boot.call(APPLY,slot)==0
            for field,(actual,saved,old) in enumerate(zip(banks(boot),expected[slot],initial)):
                assert actual==(saved if mask&(1<<field) else old),(mount,slot,field,actual,saved,old)
            assert boot.sector()==state and not boot.ops
        for slot in (8,255,0xffffffff):
            assert d.call(FIELDS,slot)==0
            assert all(d.call(op,slot,7)!=0 for op in (SAVE,APPLY,DELETE))
        for bad in (0,8,0x10007,0xffffffff): assert d.call(SAVE,0,bad)!=0
        assert d.sector()==state
        assert d.call(SAVE,6,2)==0 and d.call(FIELDS,6)==2
        assert d.call(DELETE,6)==0 and d.call(FIELDS,6)==0 and d.call(APPLY,6)!=0
        ops=len(d.ops)
        assert d.call(DELETE,6)==0 and len(d.ops)==ops
        assert dev(image,d.sector(),mount=mount).call(FIELDS,6)==0
    print('PASS both mount offsets, 8 slots, all 7 masks, native/expanded power + modes + TTL FEC, 16 zoom and 16 lamp intents/levels, local M, every excluded bank and cold reload; identical save, replace, delete, bad masks/slots')


def resident_rec(t,p=bytes(40)):
    b=struct.pack('<I',t)+bytes(p)
    return b+struct.pack('<I',min(fnv(b),0xfffffffe))


def legacy_test(image):
    base=layer.BASE.read_bytes()
    for writer_mount in (0,1):
        native=dev(base,mount=writer_mount)
        stage(native,4)
        native.put(0x1000fdc0,4)
        assert native.call(LEGACY,2)&8
        real_v2=native.sector()
        p=bytearray(40)
        for i in range(5):
            p[3*i:3*i+3]=bytes([255 if i==4 and not writer_mount else (i+1)%3,105+i,0x12+i])
        for i in range(12): p[15+2*i:17+2*i]=bytes([1+i%2,100+i])
        p[39]=0xa5
        native.u.mem_write(SCRATCH,bytes(p))
        assert native.call(COMMIT,2,SCRATCH,0)==0
        for slot,mask in ((4,3),(2,1)):
            for mount in (0,1):
                old=dev(base,native.sector(),mount=mount); new=dev(image,native.sector(),mount=mount)
                for d in (old,new):
                    stage(d,9); d.put(ZOOM+34,80)
                    d.put(0x1000fdc0,slot)
                old.call(LEGACY,1)
                assert new.call(FIELDS,slot)==mask and new.call(APPLY,slot)==0
                assert banks(old)==banks(new) and old.get(0x1000fdc2)==new.get(0x1000fdc2)
                assert not new.ops
        seed=dev(image,mount=writer_mount); stage(seed,4); assert seed.call(SAVE,4,3)==0
        assert seed.sector()==real_v2
    print('PASS genuine f4eb6127 writer V2 byte-for-byte, legacy V1/V2 apply differential, cross-mount M sentinel, D TTL and cap=80, both mirror and RF-retry byte')


def field_quiet(image):
    lamp=dev(image)
    for slot in range(8):
        stage(lamp,slot+1); assert lamp.call(SAVE,slot,(slot%7)+1)==0
    sec=lamp.sector()
    # control and selected boards receive identical counter, RF and flash service.
    a,b=[dev(image,sec,ui=True) for _ in range(2)]
    for d in (a,b):
        d.settle(); d.radio.clear()
    mask_before=b.masks()
    for j in range(128):
        assert b.call(FIELDS,j&7)==((j&7)%7)+1
        if j%2==0:
            a.service(); b.service()
        assert a.masks()==b.masks()==mask_before and a.get(0x1000fdc2)==b.get(0x1000fdc2)==0
    for _ in range(200): a.service(); b.service()
    assert not a.radio and not b.radio and not a.ops and not b.ops and b.sector()==sec
    assert a.history()==b.history() and banks(a)==banks(b)
    print('PASS 128 interleaved selections, 264 foreground RF/maintenance polls, control/query both 0 SPI bytes, 0 queued groups, 0 pending power retry, 0 flash operations')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image',type=Path,default=layer.CANDIDATE)
    a=parser.parse_args()
    if not __debug__: raise SystemExit('enable assertions')
    im=a.image.read_bytes()
    print('image sha256',sha256(im).hexdigest(),a.image,flush=True)
    for test in (image_check,masks_and_saves,legacy_test,field_quiet): test(im)

if __name__=='__main__': main()
