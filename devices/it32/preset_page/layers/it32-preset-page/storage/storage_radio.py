"""Directed OFF, duplicate recalls and the actual addressed SPI FIFO."""
from test_storage import (layer,dev,stage,banks,data,record,sector_with,MODEL,CACHE,KEY,MODE,MIRROR,
                          POWER,EXTRA,ZOOM,d3,SAVE,FIELDS,APPLY,CLEAR,LEGACY)
from unicorn import UC_HOOK_CODE

NATIVE_A9 = 0x08022dbc
RF_BUSY = 0x200000a5
POWER_PENDING = 0x1000fdc2

def a9(group,op,value):
    return bytes((0x7f,0xa9,(10+group)%16,op,value,0x35,0x3b))

def direct(d, mode_map):
    mount=d.get(0x200000c9)
    for group in range(16):
        m=mode_map.get(group,2)
        if group<4:
            d.put(MODE+mount+group,m);d.put(MIRROR+6*(mount+group),m)
        else:d.put(EXTRA+2*(group-4),m)

def binding(d,states,levels,sent,sent_levels):
    d.put(MODEL,KEY,4)
    d.put(MODEL+104,2)
    for off,mapping in ((24,sent),(40,states),(56,levels),(72,sent_levels)):
        d.u.mem_write(MODEL+off,bytes(mapping.get(i,0) for i in range(16)))

def lamp_recall(im):
    sec=sector_with(record(66))
    d=dev(im,sec,ui=True)
    d.settle(); d.radio.clear()
    assert d.call(SAVE,6,4)==0  # constructor has never run
    saved_pref=d.sector()
    binding(d,{0:2,1:1,2:0,3:2,15:1},{0:77,1:43,2:15,3:80},{},{})
    d.put(0x20000ae8,1); d.put(0x20000ae9,9)
    assert d.call(SAVE,0,4)==0
    binding(d,{0:2},{},{},{})
    assert d.call(SAVE,7,4)==0  # A explicitly unconfigured, separate pref is 66
    sec=d.sector()
    d=dev(im,sec,ui=True); direct(d,{0:0,1:0,2:0,3:0});d.settle();d.radio.clear()
    power,zoom,_=banks(d)
    d.put(0x1000fdc2,1)  # unrelated pending power must survive lamp-only recall
    assert d.call(APPLY,0)==0 and not d.radio and d.masks()==(3,1,0)
    d.settle()
    out=a9(0,0xd3,1)+a9(0,0xd1,77)+a9(1,0xd3,0)
    assert bytes(d.radio)==out,(d.radio.hex(),out.hex())
    assert d.masks()==(0,0,0) and banks(d)[:2]==(power,zoom)
    assert d.get(0x1000fdc2)==1 and data(d,0x20000ae8,2)==bytes([1,9])
    d.radio.clear()
    assert d.call(APPLY,0)==0 and not any(d.masks())
    d.settle(); assert not d.radio and not d.ops
    assert d.call(APPLY,7)==0 and d.get(MODEL+56)==0
    d.enter()
    assert d.level()==0 and d.get(MODEL+105)==1
    d.leave();d.settle();assert not d.radio
    d.put(0x20000829,6)
    d.settle()
    d.enter(); assert d.get(MODEL+105)==0 and d.level()==0
    d.leave();d.settle()
    d.put(0x20000829,5);d.settle();d.enter()
    assert d.level()==66 and d.get(CACHE+4)==66 and not d.ops
    d=dev(im,saved_pref,ui=True)
    assert d.call(APPLY,6)==0 and d.get(MODEL+56)==66 and not any(d.masks())
    print('PASS lamp-only cold/current identity, filtered A D3 ON + D1 77 and B D3 OFF (21 B), repeated recall 0 B, excluded power/zoom and power retry preserved; preset zero survives re-entry, A/B/A restores separate 66% preference')

def saved_slots(im):
    seed=dev(im)
    for i in range(8):
        stage(seed,i+1); assert seed.call(SAVE,i,i%7+1)==0
    return seed.sector()

def clear_fixture(im,sec):
    d=dev(im,sec,ui=True)
    # A and E enabled. Non-Canon D TTL, off B/C and unknown lamps are excluded.
    direct(d,{0:0,3:0,4:1})
    d.settle();d.radio.clear()
    binding(d,{0:2,1:1,2:2,3:2,4:1,5:0},{0:77,1:43,4:100},
            {0:2,1:1,3:2,4:1},{0:77,1:43,4:100})
    d.put(0x20000ae8,1);d.put(0x2000153d,1);d.put(0x20000ae9,8)
    d.put(ZOOM+32,0xffff,2);d.u.mem_write(ZOOM,b'\x08'*32)
    d.put(MODEL+4,4,4);d.put(MODEL+8,5,4);d.put(MODEL+12,0xffff,4)
    return d

def clear_live(im,sec):
    d=clear_fixture(im,sec)
    d.put(0x200000a5,128)
    old=banks(d),d.masks()
    assert d.call(CLEAR)!=0 and (banks(d),d.masks())==old and not d.radio
    d.put(0x200000a5,0)
    assert d.call(CLEAR)==0
    expected=b''.join(a9(i,0xb1,1)+a9(i,0xbc,255) for i in (0,4))
    assert bytes(d.radio)==expected,(d.radio.hex(),expected.hex())
    assert d.masks()==(1,0,0) and data(d,0x20000ae8,2)==b'\0\x08' and d.get(0x2000153d)==0
    assert data(d,MODEL+56,5)==bytes([77,43,0,0,100])
    assert banks(d)[1]==(0,bytes(16),bytes(16))
    assert not d.ops and d.sector()==sec
    d.radio.clear()
    assert d.call(CLEAR)==0 and d.masks()==(1,0,0) and not d.radio
    # Native foreground may also catch up its normal Gr mode/power shadows.
    d.settle()
    frames=[bytes(d.radio[i:i+7]) for i in range(0,len(d.radio),7)]
    lamp=[p for p in frames if len(p)==7 and p[1]==0xa9 and p[3] in (0xd1,0xd3)]
    assert lamp==[d3(0,0)],d.radio.hex()
    assert not any(d.masks())
    d.radio.clear();assert d.call(CLEAR)==0
    d.settle(); assert not d.radio and not d.ops and d.sector()==sec
    assert [d.call(FIELDS,i) for i in range(8)]==[1,2,3,4,5,6,7,1]
    d_old=dev(layer.BASE.read_bytes(),sec,ui=True)
    direct(d_old,{0:0,3:0,4:1})
    d_old.put(ZOOM+32,0xffff,2);d_old.u.mem_write(ZOOM,b'\x08'*32)
    d_old.call(LEGACY,7)
    assert banks(d_old)[:2]==banks(d)[:2]
    print('PASS clear matches op7 live power/FEC/mirrors/expanded groups and zoom; only enabled A/E get immediate B1/BC OFF (28 B), only previously ON A gets D3 OFF (7 B), duplicate before/after drain, brightness retained, 8 flash slots byte-identical')

def clear_interrupted(im,sec):
    frames=[a9(group,op,value) for group in (0,4)
            for op,value in ((0xb1,1),(0xbc,255))]
    for stop in range(1,len(frames)+1):
        d=clear_fixture(im,sec)
        zoom_before=banks(d)[1]
        entries=[]
        def inject(u,pc,size,user):
            entries.append(pc)
            if len(entries)==stop:
                d.put(RF_BUSY,128)
        hook=d.u.hook_add(UC_HOOK_CODE,inject,begin=NATIVE_A9,end=NATIVE_A9)
        try:
            assert d.call(CLEAR)!=0
        finally:
            d.u.hook_del(hook)
        completed_a=stop>2
        assert len(entries)==stop and bytes(d.radio)==b''.join(frames[:stop-1])
        assert d.get(MODE+1)==d.get(MIRROR+6)==(2 if completed_a else 0)
        assert d.get(EXTRA)==1 and banks(d)[1]==zoom_before
        assert data(d,0x20000ae8,2)==bytes([1,8]) and d.get(0x2000153d)==1
        assert d.masks()==((5,4,0xfffe) if completed_a else (4,5,0xffff))
        assert not d.ops and d.sector()==sec
        d.put(RF_BUSY,0)
        d.radio.clear()
        assert d.call(CLEAR)==0
        retry=bytes(d.radio)
        assert retry==b''.join(frames[2 if completed_a else 0:])
        assert d.get(MODE+1)==d.get(MIRROR+6)==d.get(EXTRA)==2
        assert d.masks()==(1,0,0) and data(d,0x20000ae8,2)==bytes([0,8])
        d.radio.clear()
        d.settle()
        lamp=[bytes(d.radio[i:i+7]) for i in range(0,len(d.radio),7)
              if d.radio[i+1]==0xa9 and d.radio[i+3] in (0xd1,0xd3)]
        assert lamp==[d3(0,0)] and not any(d.masks())
        d.radio.clear()
        assert d.call(CLEAR)==0
        d.settle()
        assert not d.radio and not d.ops and d.sector()==sec
        print(f'PASS clear busy at {("A B1","A BC","E B1","E BC")[stop-1]}: '
              f'nonzero return, {7*(stop-1)} B before block, {len(retry)} B on retry, '
              'A D3 OFF once, next clear 0 B, all saved slots intact')

def repeated_power(im):
    src=dev(im)
    stage(src,6)
    for i,m in enumerate([1,2,2,2,2]):
        src.put(MODE+i,m);src.put(MIRROR+6*i,m)
    for i in range(12): src.put(EXTRA+i*2,2)
    assert src.call(SAVE,0,1)==0 and src.call(SAVE,1,2)==0 and src.call(SAVE,2,4)==0
    src.put(MODE+1,1);src.put(MIRROR+6,1);src.put(POWER+1,85)
    assert src.call(SAVE,3,1)==0
    d=dev(im,src.sector(),ui=True);d.settle();d.radio.clear()
    synchronizations=[]
    d.u.hook_add(UC_HOOK_CODE,lambda *_:synchronizations.append(1),begin=0x0809f5fc,end=0x0809f5fc)
    before_lamp=(d.masks(),d.history(),data(d,0x20000ae8,2))
    assert d.call(APPLY,0)==0
    all_off=banks(d)[0]
    normal=bytes(d.radio)
    assert normal==b''.join(a9(i,0xb1,1)+a9(i,0xbc,255) for i in range(16)),normal.hex()
    assert (d.masks(),d.history(),data(d,0x20000ae8,2))==before_lamp
    d.radio.clear()
    assert d.call(APPLY,0)==0 and bytes(d.radio)==normal
    d.radio.clear();d.put(0x200000a5,128)
    assert d.call(APPLY,0)==0 and not d.radio and d.get(0x1000fdc2)==1
    d.put(0x200000a5,0)
    assert d.call(APPLY,0)==0 and bytes(d.radio)==normal and not d.get(0x1000fdc2)
    # Put an actually different A power into the FIFO before dropping the whole OFF recall.
    d.radio.clear()
    assert d.call(APPLY,3)==0 and d.radio[:14]==a9(0,0xb1,1)+a9(0,0xbc,85)
    assert banks(d)[0]!=all_off and not d.get(POWER_PENDING)
    d.radio.clear()
    nested=[]
    def reject(u,pc,size,user):
        nested.append(1)
        if len(nested)==1:d.put(RF_BUSY,128)
    h=d.u.hook_add(UC_HOOK_CODE,reject,begin=NATIVE_A9,end=NATIVE_A9)
    assert d.call(APPLY,0)==0 and len(nested)==32 and not d.radio and not d.get(POWER_PENDING)
    assert banks(d)[0]==all_off
    d.u.hook_del(h);d.put(RF_BUSY,0)
    assert d.call(APPLY,0)==0 and bytes(d.radio)==normal and banks(d)[0]==all_off
    d.put(0x1000fdc2,1)
    n=len(synchronizations); d.radio.clear()
    assert d.call(APPLY,1)==0 and d.call(APPLY,2)==0
    assert len(synchronizations)==n and d.get(0x1000fdc2)==1 and not d.radio and not d.ops
    print(f'PASS power-only explicit first/repeat {len(normal)}/{len(normal)} SPI bytes, outer busy sets retry. After accepted A BC=85, inner busy drops all 32 OFF sends: 0 SPI bytes, live bank matches OFF, pending=0. Next explicit recall submits OFF, zoom/lamp-only invoke power_sync 0 times and preserve its pending flag')

def run(im):
    sec=saved_slots(im)
    lamp_recall(im)
    clear_live(im,sec)
    clear_interrupted(im,sec)
    repeated_power(im)
