"""Append cut points and all three settings-rewrite callers, using real NOR transactions."""
import struct
from test_storage import (layer,dev,stage,banks,data,resident_rec,record,sector_with,
                          SAVE,APPLY,DELETE,FIELDS,LOAD,COMMIT,PRESERVE,FACTORY,READ_STEP,
                          FIRST,NATIVE,KEY,CURSOR,SECTOR,CACHE,ERASED,EXTRA,SCRATCH)
from storage_fixture import fnv
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_PRIMASK

def read_all(d):
    result=[]
    for i in range(8):
        mask=d.call(FIELDS,i)
        if mask:
            stage(d,20)
            assert d.call(APPLY,i)==0
            result.append((mask,tuple(bank for j,bank in enumerate(banks(d)) if mask&(1<<j))))
        else:
            result.append(None)
    return result

def seed_full(im):
    d=dev(im,sector_with(record(66),resident_rec(0x53540221)))
    for i in range(8):
        stage(d,i+1)
        assert not d.call(SAVE,i,7)   # 8 checked pairs
    assert d.get(CURSOR)==18
    while d.get(CURSOR)<31:
        stage(d,11+d.get(CURSOR))
        assert not d.call(SAVE,7,2)
    d.u.mem_write(EXTRA,bytes(v for i in range(12) for v in (1+i%2,23+i)))
    d.put(0x20000ae9,7)
    d.call(0x0802a204,0)
    full=d.sector()
    native=d.native_bytes()
    assert native[0]==0x5a and native[0x3e]==7
    return full,native

def rollover(im):
    full,native=seed_full(im)
    expected=read_all(dev(im,full))
    for caller in ('page','STEP','OEM','SR'):
        d=dev(im,full,restore=True)
        assert d.call(READ_STEP)==1
        d.put(0x1000fd3c,(d.get(0x1000fd3c,4)&~(7<<21))|(1<<21),4)
        d.ops.clear()
        depths=[]
        hooks=[d.u.hook_add(UC_HOOK_CODE,lambda u,*_:depths.append(u.reg_read(UC_ARM_REG_SP)),begin=a,end=a)
               for a in (0x08019ca4,0x08019dbc,0x08017d68,0x0809fd08)]
        if caller=='page':
            stage(d,10); assert d.call(SAVE,7,7)==0
        elif caller=='STEP':
            assert d.call(COMMIT,8+4,0,0)==0
        elif caller=='OEM':
            assert d.call(PRESERVE)==0
            # The actual preserve call has the OEM writer as its caller.
            d.call(0x0802a204,0)
        else:
            # Resident SR full allocator: first the existing step compaction,
            # then its own 11-word immutable record.
            r=sr_record(0xffffffff)
            d.u.mem_write(SCRATCH,r)
            assert d.call(0x0808db00,SCRATCH,11,SCRATCH+64)==0
            assert d.get(SCRATCH+64,4)==FIRST+(d.get(CURSOR)-1)*48
        assert d.ops.count(('erase',SECTOR))==1 and d.locked
        fresh=dev(im,d.sector(),restore=True)
        after=read_all(fresh)
        assert after[:7]==expected[:7]
        if caller!='page': assert after[7]==expected[7]
        else:
            ref=dev(im); stage(ref,10); assert after[7]==(7,banks(ref))
        assert fresh.call(READ_STEP)==(4 if caller=='STEP' else 1)
        assert fresh.get(CACHE+49)==1 and fresh.get(CACHE+4)==66
        if caller!='page': assert fresh.native_bytes()==native
        assert not fresh.ops
        for h in hooks: d.u.hook_del(h)
        print(f'PASS {caller} rollover, one erase, cold 8 slots, preference 66, STEP {fresh.call(READ_STEP)}, '
              f'cursor {fresh.get(CURSOR)}, deepest monitored SP delta {0x2001fb80-min(depths)} B')
    # One physical slot left must compact BEFORE writing either member.
    short=bytearray(full)
    off=FIRST-SECTOR+30*48
    short[off:off+48]=b'\xff'*48
    d=dev(im,bytes(short)); stage(d,11)
    assert d.call(SAVE,7,7)==0 and d.ops[0]==('erase',SECTOR)
    # A native factory reset is intentionally destructive for presets.
    d.fail_erase=True
    before=d.sector()
    assert d.call(FACTORY)!=0 and d.sector()==before
    d.fail_erase=False
    assert d.call(FACTORY)==0 and d.sector()==ERASED
    assert read_all(d)==[None]*8 and read_all(dev(im,d.sector()))==[None]*8
    print('PASS one-slot-left pair reservation, failed factory erase, factory reset and cold empty slots')
    return full

def sr_record(status):
    r=struct.pack('<I36x',0x53540210)
    return r+struct.pack('<II',fnv(r),status)

def corrupt_and_busy(im,full):
    sec=bytearray(full)
    off=FIRST-SECTOR+30*48
    sec[off:off+48]=sr_record(0x1fffe)
    for op,args in ((SAVE,(2,7)),(DELETE,(1,)),(COMMIT,(10,0,0)),(PRESERVE,())):
        d=dev(im,bytes(sec)); stage(d,19)
        assert d.call(op,*args)!=0 and not d.ops and d.sector()==bytes(sec)
    # Foreign types, erased type with a foreign tail, bad journal header.
    cases=[sector_with(resident_rec(0x53540280)),sector_with(b'\xff'*4+b'\x11'+b'\xff'*43)]
    bad=bytearray(ERASED); struct.pack_into('<I',bad,0x3000,0xffff5031); cases.append(bytes(bad))
    for sec in cases:
        d=dev(im,sec); stage(d,1)
        assert d.call(SAVE,0,7)!=0 and d.call(PRESERVE)!=0 and not d.ops and d.sector()==sec
    d=dev(im,full); d.fail_erase=True; stage(d,18)
    assert d.call(SAVE,2,7)!=0 and d.sector()==full
    d.fail_erase=False
    assert d.call(SAVE,2,7)==0 and d.call(FIELDS,2)==7
    print('PASS live SR protects full journal on all erase-capable routes, foreign formats fail closed, failed erase followed by retry')

def cuts(im):
    base=dev(im); stage(base,2)
    assert base.call(SAVE,3,7)==0
    before=base.sector()
    old=read_all(dev(im,before))[3]
    stage(base,3); target=(7,banks(base))
    for i in range(24):
        d=dev(im,before); stage(d,3)
        d.fail_at=FIRST+2*48+i*4
        assert d.call(SAVE,3,7)!=0
        assert read_all(dev(im,d.sector()))[3]==old
        assert d.locked and d.u.reg_read(UC_ARM_REG_PRIMASK)==0
        d.fail_at=None
        assert d.call(SAVE,3,7)==0 and read_all(dev(im,d.sector()))[3]==target
    captures=[]
    base.after_word=lambda _:captures.append(base.sector())
    assert base.call(SAVE,3,7)==0 and len(captures)==24
    for i,sec in enumerate(captures): assert read_all(dev(im,sec))[3]==(target if i==23 else old)
    # A bad companion / cross-slot reference with a perfectly checksummed root is rejected before live mutations.
    for off in (0,4,43,44,48+38,48+39):
        sec=bytearray(before)
        start=FIRST-SECTOR
        sec[start+off]^=1
        if off>=48: struct.pack_into('<I',sec,start+48+44,min(fnv(sec[start+48:start+48+44]),0xfffffffe))
        d=dev(im,bytes(sec)); stage(d,12); live=banks(d)
        assert d.call(FIELDS,3)==0 and d.call(APPLY,3)!=0 and banks(d)==live
    print('PASS every 24-word append cut and 24 injected word failures/retries, previous complete pair until final root hash, malformed pair and no partial apply')

def rewrite_cuts(im,full):
    d=dev(im,full,restore=True)
    d.put(0x1000fd3c,1<<21,4)
    previous=read_all(dev(im,full))
    captures=[]
    d.after_erase=lambda:captures.append(d.sector())
    d.after_word=lambda _:captures.append(d.sector())
    assert d.call(COMMIT,11,0,0)==0 and captures[0]==ERASED
    present=set()
    for sec in captures:
        fresh=dev(im,sec); observed=read_all(fresh)
        new=set(i for i,s in enumerate(observed) if s is not None)
        assert present<=new
        assert all(observed[i]==previous[i] for i in new)
        present=new
    assert present==set(range(8))
    print(f'PASS shared-sector erase plus every program boundary ({len(captures)} cold boots), blank just after erase; every visible slot restores one complete old snapshot')

def run(im):
    full=rollover(im)
    corrupt_and_busy(im,full)
    cuts(im)
    rewrite_cuts(im,full)
