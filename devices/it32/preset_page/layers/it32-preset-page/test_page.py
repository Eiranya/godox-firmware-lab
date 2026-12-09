"""Exercise native input, LCD frames, dialog safeguards and navigation in the final package."""
from pathlib import Path
import struct, sys, hashlib
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path[:0]=[str(ROOT/'it32-auto-off/manual-wake'),str(ROOT/'it32-ui-work/drawer-icons')]
import test_lock, replay
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
from unicorn import UC_HOOK_CODE
PAGE=0x1000fa78
SLOT=0x1000fdc0
EVIDENCE=HERE/'evidence'

def check(path, rendered=True):
    replay.fg.PINS[path]=hashlib.sha256(path.read_bytes()).hexdigest()
    v=replay.Drawer(path);v.place(162);b=v.b
    def obj(): return b.get(PAGE,4)
    def dlg(): return b.get(PAGE+10)
    def shot(name):
        if rendered: replay.png(EVIDENCE/(name+'.png'),v.fb)
    def sample(x,y,down,frames=1):
        for i in range(frames):
            v.sample(x,y,down);replay.fg.advance(b,1)
    def tap(x,y):
        sample(x,y,1,3);v.sample(x,y,0);replay.fg.advance(b,6)
    def swipe(x,a,end):
        sample(x,a,1,3)
        for y in range(a,end,-5 if end<a else 5):sample(x,y,1)
        sample(x,end,1,2);v.sample(x,end,0);replay.fg.advance(b,8)
    cards = 0x20001854
    order = []
    hook = b.u.hook_add(UC_HOOK_CODE, lambda u,*_: order.append(u.reg_read(UC_ARM_REG_R1)),
                        begin=0x08048330,end=0x08048330)
    b.call(0x0803e0c8)
    b.u.hook_del(hook)
    assert order[:8] == [b.get(cards+k,4) for k in (0x34,0x94,0x14,0xb4,0xd4,0xf4,0x54,0x74)]
    v.place(0);shot('drawer-top')
    sync = b.get(0x2000153a)
    tap(230,44)
    assert b.get(0x2000153a)!=sync and not obj()
    v.place(162);shot('drawer')
    sync = b.get(0x2000153a)
    tap(82,128);assert obj() and not dlg() and b.get(0x2000153a)==sync;shot('presets')
    def pixel(x,y): return struct.unpack_from('<H',v.fb,2*(320*y+x))[0]
    for i in range(4):
        top = 35+34*i
        assert pixel(246,top)==pixel(246,top+29)==0x4a69
        assert pixel(182,top+14)==pixel(310,top+14)==0x4a69
        if i<3: assert all(pixel(246,y)==0x1082 for y in range(top+30,top+34))
    assert all(pixel(x,y)==0x2125 for x in (185,307) for y in range(142,162))
    for y in (67,101,135):tap(246,y);assert not dlg()
    tap(308,93);assert dlg()==1;tap(82,134);assert not dlg()
    print('PASS native sync/preset touch targets and wheel registration match visual order; four 129x30 buttons, four-pixel gaps and expanded edge hit',flush=True)
    emitted=[]
    def trace(u,pc,size,d):emitted.append((pc,u.reg_read(UC_ARM_REG_R0)))
    hooks=[b.u.hook_add(UC_HOOK_CODE,trace,begin=addr,end=addr) for addr in [0x0803e484,0x08019dbc,0x08019ca4]]
    initial=b.get(SLOT)
    swipe(86,145,60);assert b.get(SLOT)==(initial+2)%8,(b.get(SLOT),initial)
    for _ in range(8):
        b.put(0x20000094,1,4);b.call(0x0803b670,0,0x2002d000)
    assert b.get(SLOT)==(initial+2)%8
    tap(248,82);assert dlg()==1;shot('save-fields');mask=b.get(PAGE+11)
    tap(252,80);assert b.get(PAGE+11)==(mask^4)
    tap(82,134);assert not dlg()
    tap(242,146);assert dlg()==4;tap(82,134);assert not dlg()
    assert not emitted,emitted[:10]
    print('PASS native touch opens preset page, cyclic touch/dial browsing, masks and cancellations; zero RF SPI bytes or flash program/erase calls in trace',flush=True)
    selected=b.get(SLOT)
    for _ in range(3):
        swipe(240,123,54);assert not obj() and v.position(v.outer)==172
        swipe(220,18,89);assert obj() and b.get(SLOT)==selected
    tap(291,15);assert not obj() and v.position(v.outer)==0
    tap(82,128);assert obj() and b.get(SLOT)==selected,(obj(),b.get(SLOT),selected)
    print('PASS three master round trips, header back to shortcuts, slot retained across both routes',flush=True)
    for h in hooks:b.u.hook_del(h)
    return v
def check_drawer_keys(path):
    v = replay.Drawer(path)
    b = v.b
    cards = 0x20001854
    group = b.get(0x20001058,4)
    b.call(0x0803e0c8)
    b.call(0x08036828)
    b.call(0x0804842c,b.get(cards+0x34,4))
    def wheel_to(card):
        b.put(0x20000094,1,4)
        replay.fg.advance(b,6)
        b.call(0x0804854c,group)
        assert b.u.reg_read(UC_ARM_REG_R0)==b.get(cards+card,4)
    def press_set():
        for state in (0x2000,0x3000):
            b.put(0x40020810,state,4)
            replay.fg.advance(b,6)
    wheel_to(0x94)
    sync = b.get(0x2000153a)
    press_set()
    assert b.get(0x2000153a)!=sync and not b.get(PAGE,4)
    for card in (0x14,0xb4,0xd4,0xf4,0x54): wheel_to(card)
    sync = b.get(0x2000153a)
    press_set()
    assert b.get(PAGE,4) and b.get(0x2000153a)==sync
    print('PASS encoder and physical SET input activate sync and presets in row-major order',flush=True)

if __name__=='__main__':
    path=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HERE/'candidate/iT32_V1.18.bin'
    check(path,len(sys.argv)==1)
    check_drawer_keys(path)
