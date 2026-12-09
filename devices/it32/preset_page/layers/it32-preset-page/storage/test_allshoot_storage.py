"""Rebuild the storage layer in a temporary directory and exercise its All-Shoot transactions."""
import argparse
from hashlib import md5, sha256
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.dont_write_bytecode = True
from test_storage import (layer, dev, data, stage, banks, record, resident_rec, sector_with,
                          ERASED, FIRST, SECTOR, CURSOR, CACHE, LOAD, LEGACY, COMMIT,
                          SAVE, DELETE, FIELDS, PRESERVE, FACTORY, READ_STEP, SCRATCH)
from storage_fixture import fnv
from storage_transactions import read_all, sr_record
from unicorn.arm_const import UC_ARM_REG_PRIMASK

ON, V2, TAG = 0xa5, 0x53540200, 0x41530100
JOURNAL, STATE, LIVE = FIRST-16, 0x1000fdc3, 0x1000ff84
WORD_SIZE, SLOT_SIZE, SLOTS = 4, 48, 31
READ, WRITE = 0x08094015, 0x08094019


def build_for_test(path):
    # Keep test artifacts separate from any simultaneous integration build.
    with TemporaryDirectory(dir=layer.HERE) as tmp:
        root = Path(tmp)
        with patch.multiple(layer, BUILD=root, MANIFEST=root/'patch.json'):
            manifest = layer.rebuild()
            refs = layer.manifest_sections()
            solo = bytearray(layer.BASE.read_bytes())
            layer.apply(solo)
            layer.seal(solo)
    image = path.read_bytes() if path else bytes(solo)
    assert len(image) == len(solo) and image[layer.BODY:layer.BODY+16] == md5(image[:layer.BODY]).digest()
    assert image[0xa0000:layer.BODY] == solo[0xa0000:layer.BODY] and image[layer.BODY+16:] == solo[layer.BODY+16:]
    for addr, _, new in refs:
        off = addr-layer.APP
        assert image[off:off+len(new)] == new, f'image differs from linked sources at {addr:#010x}'
    print('image sha256', sha256(image).hexdigest(), path or 'isolated storage build')
    print('linked payload', manifest['payload_start'], manifest['payload_end'], manifest['payload_sha256'])
    print('callable Thumb entries', hex(READ), hex(WRITE), flush=True)
    return image


def setting(value):
    prefix = struct.pack('<II', V2, TAG | value)
    return prefix + struct.pack('<I', fnv(prefix)) + bytes([255])*(SLOT_SIZE-12)


def no_write_read(d, read, value):
    ccm = data(d, 0x10000000, 0x10000)
    globals_ = data(d, 0x20000000, 0x2000)
    before, ops, radio = d.sector(), d.ops[:], bytes(d.radio)
    assert d.call(read) == value
    assert data(d, 0x10000000, 0x10000) == ccm and data(d, 0x20000000, 0x2000) == globals_
    assert d.sector() == before and d.ops == ops and d.radio == radio


def legacy_and_read(im, read, save):
    base = layer.BASE.read_bytes()
    # Genuine pre-feature P1 V2, STEP, brightness preference and no switch record.
    d = dev(base, sector_with(record(66), resident_rec(0x53540221)))
    stage(d, 4)
    d.put(0x1000fdc0, 0)
    assert d.call(LEGACY, 2) & 8
    legacy = d.sector()
    fresh = dev(im, legacy)
    no_write_read(fresh, read, 0)
    assert fresh.call(save, 0) == 0 and not fresh.ops
    for bad in (1, 0xff, 0x1a5, 0xffffffff):
        assert fresh.call(save, bad) != 0 and fresh.sector() == legacy and not fresh.ops
    assert fresh.call(save, ON) == 0
    with_switch = fresh.sector()
    assert with_switch[FIRST-SECTOR+3*SLOT_SIZE:FIRST-SECTOR+4*SLOT_SIZE] == setting(ON)
    assert dev(im, with_switch).call(FIELDS, 0) == 3
    for mount in (0, 1):
        results = []
        for sec in (legacy, with_switch):
            old = dev(base, sec, mount=mount)
            old.call(LOAD)
            assert old.get(CACHE+53) == 0 and old.get(CACHE+4) == 66
            stage(old, 9)
            old.put(0x1000fdc0, 0)
            old.call(LEGACY, 1)
            results.append(banks(old))
            assert old.call(READ_STEP) == 1 and not old.ops
        assert results[0] == results[1]
    fresh = dev(im, with_switch, ui=True)
    fresh.put(STATE, 2)
    fresh.put(CURSOR, 255)
    fresh.put(LIVE, 0x77)
    no_write_read(fresh, read, ON)
    no_write_read(dev(im), read, 0)
    print('PASS startup reads leaving CCM, main globals, flash and SPI untouched, default OFF, '
          'exact input domain, old P1 V2/STEP/preference recognized by both loaders and both mount offsets')


def malformed(im, read, save):
    valid_off = setting(0)
    bad_hash = bytearray(valid_off)
    bad_hash[8] ^= 1
    not_erased = bytearray(valid_off)
    not_erased[-1] = 0
    for bad in (bytes(bad_hash), valid_off[:8]+bytes([255])*40, bytes(not_erased), setting(1),
                struct.pack('<I', V2+1)+valid_off[4:]):
        no_write_read(dev(im, sector_with(setting(ON), bad)), read, ON)
    no_write_read(dev(im, sector_with(setting(ON), setting(0))), read, 0)
    for off in (JOURNAL-SECTOR, JOURNAL-SECTOR+4, JOURNAL-SECTOR+0x5e0):
        sec = bytearray(sector_with(setting(ON)))
        sec[off] ^= 1
        d = dev(im, bytes(sec))
        no_write_read(d, read, 0)
        assert d.call(save, ON) != 0 and not d.ops
    d = dev(im, sector_with(resident_rec(0x53540280)))
    assert d.call(save, ON) != 0 and not d.ops
    print('PASS torn checksum, partial prefix, dirty reserved tail, unsupported value, foreign envelope '
          'fall back to previous setting, corrupt layouts refuse writes')


def append_failures(im, read, save):
    empty = dev(im)
    empty.fail_unlock = True
    assert empty.call(save, ON) != 0 and not empty.ops and empty.sector() == ERASED
    empty.fail_unlock = False
    empty.fail_at = JOURNAL
    assert empty.call(save, ON) != 0 and empty.sector() == ERASED and empty.locked
    empty.fail_at = None
    captures = []
    empty.after_word = lambda _: captures.append(empty.sector())
    assert empty.call(save, ON) == 0
    assert [dev(im, sec).call(read) for sec in captures] == [0,0,0,ON]
    for old, new in ((0, ON), (ON, 0)):
        initial = sector_with(setting(old))
        for word in range(3):
            d = dev(im, initial)
            d.put(LIVE, old)
            d.fail_at = FIRST+SLOT_SIZE+WORD_SIZE*word
            assert d.call(save, new) != 0 and d.locked and not d.u.reg_read(UC_ARM_REG_PRIMASK)
            assert d.call(read) == dev(im, d.sector()).call(read) == old and d.get(LIVE) == old
            d.fail_at = None
            assert d.call(save, new) == 0 and dev(im, d.sector()).call(read) == new and d.get(LIVE) == old
            before = len(d.ops)
            assert d.call(save, new) == 0 and len(d.ops) == before
        d = dev(im, initial)
        cuts = []
        d.after_word = lambda _: cuts.append(d.sector())
        assert d.call(save, new) == 0
        assert [dev(im, sec).call(read) for sec in cuts] == [old,old,new]
    print('PASS unlock/header failures, ON and OFF each fail/retry at all 3 words, '
          'cold replay of every append boundary, identical saves issue zero writes')


def seed_full(im, save):
    d = dev(im, sector_with(record(66), resident_rec(0x53540221)))
    assert d.call(save, ON) == 0
    for i, mask in enumerate((1,2,3,4,5,6,7,7)):
        stage(d, 2+i)
        assert d.call(SAVE, i, mask) == 0
    while d.get(CURSOR) < SLOTS:
        assert d.call(COMMIT, 9, 0, 0) == 0
    d.put(0x20000ae9, 7)
    d.call(0x0802a204, 0)
    return d.sector()


def restored(im, full):
    d = dev(im, full, restore=True)
    d.put(0x1000fd3c, (d.get(0x1000fd3c,4) & ~(7<<21)) | (1<<21), 4)
    assert d.call(READ_STEP) == 1
    d.ops.clear()
    return d


def compaction(im, read, save):
    full = seed_full(im, save)
    before = read_all(dev(im, full))
    for caller in ('allshoot', 'preset', 'STEP', 'OEM', 'SR'):
        d = restored(im, full)
        native_before = d.native_bytes()
        if caller == 'allshoot':
            assert d.call(save, ON) == 0 and not d.ops
            assert d.call(save, 0) == 0
        elif caller == 'preset':
            assert d.call(DELETE, 7) == 0
        elif caller == 'STEP':
            assert d.call(COMMIT, 12, 0, 0) == 0
        elif caller == 'OEM':
            assert d.call(PRESERVE) == 0
            d.call(0x0802a204, 0)
        else:
            d.u.mem_write(SCRATCH, sr_record(0xffffffff))
            assert d.call(0x0808db00, SCRATCH, 11, SCRATCH+64) == 0
        assert d.ops.count(('erase', SECTOR)) == 1
        f = dev(im, d.sector(), restore=True)
        assert f.call(read) == (0 if caller == 'allshoot' else ON)
        assert read_all(f) == (before[:7]+[None] if caller == 'preset' else before)
        assert f.get(CACHE+49) == 1 and f.get(CACHE+4) == 66 and f.native_bytes() == native_before
        assert f.call(READ_STEP) == (4 if caller == 'STEP' else 1) and not f.ops
        print(f'PASS {caller} rollover, one erase, cold switch, eight slot results, STEP, OEM and brightness')
    d = restored(im, full)
    assert d.call(save, 0) == 0
    while d.get(CURSOR) < SLOTS:
        assert d.call(COMMIT, 9, 0, 0) == 0
    d = restored(im, d.sector())
    assert d.call(save, 0) == 0 and not d.ops
    assert d.call(save, ON) == 0 and d.ops.count(('erase', SECTOR)) == 1
    fresh = dev(im, d.sector())
    assert fresh.call(read) == ON and read_all(fresh) == before
    print('PASS full OFF -> ON preserves all eight slots and cold ON, identical OFF at full cursor costs zero writes')
    d = restored(im, full)
    d.fail_erase = True
    assert d.call(save, 0) != 0 and d.sector() == full and d.call(read) == ON
    assert d.call(FACTORY) != 0 and d.sector() == full and d.call(read) == ON
    d.fail_erase = False
    assert d.call(FACTORY) == 0 and d.sector() == ERASED
    assert d.call(read) == dev(im, d.sector()).call(read) == 0 and d.call(save, 0) == 0
    live_sr = sr_record(0x1fffe)
    for sector in (sector_with(setting(ON), live_sr), full):
        sector = bytearray(sector)
        if sector == full:
            pos = FIRST-SECTOR+(SLOTS-1)*SLOT_SIZE
            sector[pos:pos+SLOT_SIZE] = live_sr
        d = dev(im, bytes(sector))
        assert d.call(save, 0) != 0 and d.sector() == bytes(sector) and not d.ops and d.call(read) == ON
    print('PASS failed rollover and factory erases retain ON, factory reset -> OFF, active SR guards free and full journal')
    return full


def rollover_cuts(im, read, save, full):
    d = restored(im, full)
    states = []
    d.after_erase = lambda: states.append((SECTOR, d.sector()))
    d.after_word = lambda address: states.append((address, d.sector()))
    assert d.call(save, 0) == 0
    final = d.sector()
    positions = {}
    for i in range(SLOTS):
        addr = FIRST+i*SLOT_SIZE
        slot = final[addr-SECTOR:addr-SECTOR+SLOT_SIZE]
        for value in (0, ON):
            if slot == setting(value):
                assert value not in positions
                positions[value] = addr
    assert set(positions) == {0,ON} and positions[0] > positions[ON]
    expected = 0
    for addr, sec in states:
        if addr == positions[ON]+8:
            expected = ON
        if addr == positions[0]+8:
            expected = 0
        assert dev(im, sec).call(read) == expected
    for word in range(3):
        # A failed restore of ON consumes one slot, so a good next slot can retain it.
        d = restored(im, full)
        d.fail_at = positions[ON]+4*word
        assert d.call(PRESERVE) == 0 and dev(im, d.sector()).call(read) == ON
        next_pos = positions[ON]+SLOT_SIZE-SECTOR
        assert d.sector()[next_pos:next_pos+SLOT_SIZE] == setting(ON)
        assert d.ops.count(('erase', SECTOR)) == 1
        # Failing the requested new OFF retains the committed ON; next attempt does not erase.
        d = restored(im, full)
        d.fail_at = positions[0]+4*word
        assert d.call(save, 0) != 0 and d.call(read) == dev(im,d.sector()).call(read) == ON
        d.fail_at = None
        assert d.call(save, 0) == 0 and dev(im,d.sector()).call(read) == 0
        assert d.ops.count(('erase', SECTOR)) == 1
    d = restored(im, full)
    d.fail_at = FIRST+4  # an earlier preset copy fails after erase
    assert d.call(PRESERVE) != 0 and dev(im, d.sector()).call(read) == ON
    print(f'PASS {len(states)} cold boots across shared erase/rewrite, default OFF after erase until old ON '
          'commits, ON until new OFF commits, 3 restore-word and 3 final-word failures/retries')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, help='also verify and execute a specific merged package')
    args = parser.parse_args()
    if not __debug__:
        parser.error('run without Python optimization')
    im = build_for_test(args.image)
    legacy_and_read(im, READ, WRITE)
    malformed(im, READ, WRITE)
    append_failures(im, READ, WRITE)
    full = compaction(im, READ, WRITE)
    rollover_cuts(im, READ, WRITE, full)
    print('PASS All-Shoot storage transactions')


if __name__ == '__main__':
    main()
