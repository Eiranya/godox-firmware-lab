"""Exercise the local entry layer with an instrumented C-ABI page_open stand-in."""
from hashlib import md5, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import hooks
sys.path[:0] = [str(hooks.ROOT/'it32-auto-off/manual-wake'), str(hooks.ROOT/'it32-ui-work/drawer-icons')]
import test_lock, test_shutdown, replay
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC

OPEN, SCAN, READER = 0x08090000, 0x0801e0f4, 0x0803b670
LOCK, CFG, OVERLAY = 0x20000b86, 0x2000153e, 0x20000c84

def keys(b, mask):
    b.put(0x40020010, (0 if mask&1 else 0x100) | (0 if mask&4 else 0x200),4)
    b.put(0x40020810,0 if mask&2 else 0x1000,4)
    b.call(SCAN)

def check_ui(path):
    d = replay.Drawer(path)
    b = d.b
    d.place(162)
    label = b.get(0x200018b0,4)
    raw = bytes(b.u.mem_read(b.get(label+0x24,4),16)).split(b'\0')[0]
    assert raw.decode() == '预设', raw
    replay.png(hooks.HERE/'shortcut.png',d.fb)
    assert b.get(0x1000fdd0,4) == 0
    calls = []
    b.u.hook_add(UC_HOOK_CODE,lambda *_: calls.append(1),begin=OPEN,end=OPEN)
    for _ in range(4):
        d.sample(82,128,True)
        replay.fg.advance(b,1)
    d.sample(82,128,False)
    replay.fg.advance(b,8)
    assert calls == [1] and b.get(LOCK)==0, calls
    print('PASS native drawer tap invokes page_open once, caption set, strip absent')
    for _ in range(2):
        for mask in (6,6,6,6,6,6,6,2,2,0):
            keys(b,mask)
            b.call(READER,0,0x2002d000)
            assert b.get(0x2002d00e)==0
        expected = 1 - _
        assert (b.get(LOCK), b.get(CFG))==(expected,expected)
        assert bool(b.get(OVERLAY,4)) == bool(expected)
    assert calls == [1]
    print('PASS two MENU+SET chords lock/unlock, with hold and staggered release')

def check_roles(image):
    # Use the known single/master/receiver scene constructors and LVGL pointer poll.
    work = hooks.ROOT.parent/'2026-12-08/gen/work'
    sys.path.insert(0,str(work/'step-nonmaster'))
    import test_step
    for scene, enabled in ((0,False),(1,True),(2,False)):
        for lang in (0,1):
            b = test_step.Board(image,scene,lang)
            b.open()
            card = b.word(test_step.CARD)
            assert bool(b.call(0x0804dd18,card,128)) != enabled
            # The focused drawer initially shows the bottom row in this fixture.
            b.tap(236,45)
            assert b.byte(test_step.PAGE) == (3 if enabled else 0)
    print('PASS master Link enables and opens, camera and receiver Link disable in both languages')

def check_power(path):
    test_shutdown.OUTPUT=path
    test_lock.OUTPUT=path
    test_lock.test_manual('SET')
    b = test_lock.board(path)
    test_lock.blank(b)
    for mask in (0,6,6,6,6,6,4,0):
        keys(b,mask)
    assert b.get(test_lock.JOB) == 0xa7 and not b.get(LOCK) and not b.get(0x1000fdd8,2)
    test_lock.storm(b,32)
    assert b.on == [0x29] and b.get(test_lock.PWM,4) == 28
    print('PASS MENU+SET while dark wakes display once and consumes the chord')
    test_shutdown.foreground()
    test_shutdown.rtc()
    test_shutdown.manual(True)
    test_shutdown.manual(False)
    b=test_lock.board(path)
    keys(b,0)
    off=[]
    # The fixture already traps OFF. Observe dispatch at its call instruction.
    b.u.hook_add(UC_HOOK_CODE,lambda u,*_: (off.append(1),u.reg_write(UC_ARM_REG_PC,0x0801e33b)),begin=0x0801e336,end=0x0801e336)
    for i in range(60): keys(b,1)
    assert off==[1] and not b.get(LOCK)
    print('PASS PA8 long hold reaches native shutdown once from GPIO samples')

def main():
    image=bytearray(hooks.BASELINE.read_bytes())
    hooks.apply(image,OPEN)
    image[OPEN-hooks.BASE:OPEN-hooks.BASE+2]=bytes.fromhex('7047')
    image[0xe1000:0xe1010]=md5(image[:0xe1000]).digest()
    with TemporaryDirectory() as temp:
        path=Path(temp)/'entry-test.bin'
        path.write_bytes(image)
        replay.fg.PINS[path]=sha256(image).hexdigest()
        check_ui(path)
        check_power(path)
        check_roles(path.read_bytes())

if __name__=='__main__': main()
