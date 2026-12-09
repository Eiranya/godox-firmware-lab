"""Exercise the whole candidate with the native drawer, flash controller and power paths."""
from pathlib import Path
import hashlib, sys
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT/'it32-remember'))
import storage_fixture as sf
sys.modules.pop('build');sys.path.remove(str(ROOT/'it32-remember'))
from test_page import PAGE, SLOT, EVIDENCE, replay, test_lock
import test_shutdown
sys.path[:0]=[str(HERE/'entry')];import test_entry

def run(path):
    replay.fg.PINS[path]=hashlib.sha256(path.read_bytes()).hexdigest()
    initial=sf.sector_with()
    def start():
        def device(image,mount):return sf.Device(image,initial,mount,pool_end=PAGE)
        board=replay.fg.Board;replay.fg.Board=device
        try:v=replay.Drawer(path)
        finally:replay.fg.Board=board
        v.place(162)
        return v,v.b
    def tap(x,y):
        for _ in range(3):v.sample(x,y,1);replay.fg.advance(b,1)
        v.sample(x,y,0);replay.fg.advance(b,7)
    def chord():
        for mask in (6,6,6,6,6,6,2,0):
            test_entry.keys(b,mask);b.call(test_entry.READER,0,0x2002d000)
    v,b=start();tap(82,128);assert b.get(PAGE,4);b.ops.clear();b.radio.clear()
    chord();assert b.get(test_entry.LOCK)==1 and b.get(test_entry.OVERLAY,4)
    chord();assert b.get(test_entry.LOCK)==0 and not b.get(test_entry.OVERLAY,4) and b.get(PAGE,4)
    print('PASS MENU+SET locks and unlocks while the preset page owns the encoder',flush=True)
    tap(248,82);tap(252,80);assert b.get(PAGE+11)==7;tap(244,135)
    assert b.get(PAGE+12)==7 and b.get(PAGE+15)==1 and b.ops and not b.radio,(b.get(PAGE+12),b.get(PAGE+15),b.ops,b.radio)
    saved=b.sector();initial=saved
    v,b=start();tap(82,128);assert b.get(PAGE+12)==7
    replay.png(EVIDENCE/'saved.png',v.fb);b.ops.clear()
    tap(248,82);tap(48,80);tap(155,80);assert b.get(PAGE+11)==4;tap(245,135);assert b.get(PAGE+10)==2
    tap(80,135);assert b.sector()==saved and not b.ops
    tap(248,82);tap(48,80);tap(155,80);tap(245,135);tap(245,135)
    assert b.get(PAGE+12)==4 and b.ops; initial=b.sector()
    v,b=start();tap(82,128);assert b.get(PAGE+12)==4
    tap(247,46);assert b.get(PAGE+15)==1 and b.sector()==initial
    # Confirm clear through the page, including retention of the lamp-only slot.
    b.put(0x1000ff20,83)
    tap(242,146);assert b.get(PAGE+10)==4
    tap(245,135);assert b.get(PAGE+15)==1 and b.get(0x1000ff20)==70
    assert b.get(PAGE+12)==4 and b.sector()==initial
    for addr,bad in ((0x200000bc,6),(0x20000be3,0),(0x20000af9,2)):
        previous=b.get(addr);b.put(addr,bad)
        for y in (46,82,146):
            tap(245,y);assert not b.get(PAGE+10) and not b.get(PAGE+15) and b.sector()==initial
        b.put(addr,previous)
    print('PASS confirmed live clear resets current power and preserves the slot; unsupported roles block live actions',flush=True)
    tap(245,114);assert b.get(PAGE+10)==3;tap(80,135);assert b.get(PAGE+12)==4 and b.sector()==initial
    tap(245,114);tap(245,135);assert not b.get(PAGE+12) and b.sector()!=initial
    print('PASS UI save of all 3 fields, reboot, overwrite cancellation, lamp-only overwrite, reboot, recall and confirmed deletion',flush=True)
    b.put(0x20001532,1);b.put(test_shutdown.MINUTES,29);b.put(test_shutdown.TICKS,2989,2)
    replay.fg.advance(b,10);assert b.get(test_shutdown.TICKS,2)==2999
    replay.fg.advance(b,1,replay.fg.OFF)
    print('PASS auto-off reaches 30-minute threshold with preset page open (accelerated clock)',flush=True)
    v,b=start();tap(82,128);assert b.get(PAGE,4)
    # Account for the last local touch in the OEM inactivity clock.
    try:replay.fg.advance(b,4900,replay.fg.WFI)
    except AssertionError:print('STOP diagnostic',b.get(0x20000120,4),b.get(0x20000aba,2),b.get(0x2000009d));raise
    assert b.get(0xe000ed10,4)&4
    print('PASS native deep-sleep WFI reached with preset page open',flush=True)
    test_shutdown.OUTPUT=path;test_shutdown.foreground();test_shutdown.rtc();test_shutdown.manual(True);test_shutdown.manual(False)
    test_entry.check_roles(path.read_bytes())
if __name__=='__main__':run(HERE/'candidate/iT32_V1.18.bin')
