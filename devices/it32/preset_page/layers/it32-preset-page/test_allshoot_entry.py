"""Exercise All-Shoot through the native drawer and cold OEM settings loader."""
import argparse
from hashlib import md5, sha256
from pathlib import Path
import struct
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'it32-remember'))
import storage_fixture as sf
sys.path.insert(0, str(ROOT / 'it32-ui-work/drawer-icons'))
import replay
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

LIVE, TILE = 0x1000ff84, 0x1000ff88
SAVE = 0x08094018
CLICK, LABEL = 0x080a08dc, 0x0804ab8c


def cold_drawer(path, sector):
    def device(image, mount):
        return sf.Device(image, sector, mount, pool_end=0x1000fa78, restore_oem=True)

    with patch.object(replay.fg, 'Board', device):
        drawer = replay.Drawer(path)
    board = drawer.b
    # Scroll to the bottom, then hit-test against the actual LVGL card rectangle.
    board.call(0x0804f844, drawer.grid, 400, 0)
    replay.fg.advance(board, 10)
    assert board.sector() == sector and not board.ops
    return drawer


def press(drawer):
    b = drawer.b
    tile = b.get(TILE, 4)
    assert tile
    left, top, right, bottom = struct.unpack('<4h', b.u.mem_read(tile + 20, 8))
    x, y = (left + right) // 2, (top + bottom) // 2
    assert 0 <= x < 320 and 0 <= y < 172
    calls, labels = [], []

    def trace(u, pc, _size, _data):
        if pc == LABEL:
            text = bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1), 16)).split(b'\0')[0]
            if text.startswith((b'Gr', b'All-Shoot')):
                labels.append(text)
        else:
            calls.append((pc, u.reg_read(UC_ARM_REG_R0)))

    hooks = [b.u.hook_add(UC_HOOK_CODE, trace, begin=pc, end=pc) for pc in (CLICK, SAVE, LABEL)]
    try:
        for _ in range(3):
            drawer.sample(x, y, True)
            replay.fg.advance(b, 1)
        drawer.sample(x, y, False)
        replay.fg.advance(b, 7)
    finally:
        for hook in hooks:
            b.u.hook_del(hook)
    assert sum(pc == CLICK for pc, _ in calls) == 1, calls
    return [arg for pc, arg in calls if pc == SAVE], labels


def run(path):
    image = path.read_bytes()
    assert md5(image[:0xe1000]).digest() == image[0xe1000:0xe1010]
    replay.fg.PINS[path] = sha256(image).hexdigest()
    print('image sha256', replay.fg.PINS[path], flush=True)
    initial = bytearray(sf.sector_with())
    native = sf.NATIVE - sf.SECTOR
    initial[native:native + 80] = b'\x5a' + bytes(79)
    drawer = cold_drawer(path, bytes(initial))
    on_sector = None
    for old, new in ((0, 0xa5), (0xa5, 0)):
        b = drawer.b
        assert b.get(LIVE) == old
        snapshot = b.sector()
        # Fail at the first flash word of the next existing journal slot.
        b.fail_at = sf.FIRST + 48 * b.get(sf.CURSOR)
        saves, labels = press(drawer)
        assert saves == [new] and not labels and b.get(LIVE) == old, (saves, labels)
        assert ('word', b.fail_at) in b.ops and b.sector() == snapshot
        b.fail_at = None
        saves, labels = press(drawer)
        assert saves == [new] and b.get(LIVE) == new
        expected = [b'All-Shoot ON', b'Gr+'] if new else [b'All-Shoot OFF', b'Gr-']
        assert labels == expected, labels
        snapshot = b.sector()
        assert snapshot[native:] == initial[native:]
        if new:
            on_sector = snapshot
        drawer = cold_drawer(path, snapshot)
        assert drawer.b.get(LIVE) == new
        print(f'PASS {old:#04x} -> {new:#04x}: failure, retry, native labels, cold restore', flush=True)

    # No valid OEM record: the scanner takes the factory-default branch. Check
    # the restored value at its entry, before unrelated OEM default provisioning.
    sidecar_only = bytearray(on_sector)
    sidecar_only[native:] = b'\xff' * (len(sidecar_only) - native)
    d = sf.Device(image, bytes(sidecar_only), ui=False)
    d.call(0x080239b0, end=0x08023a68)
    assert d.get(LIVE) == 0xa5 and not d.ops
    print('PASS persisted ON is restored before the empty-OEM settings branch', flush=True)

    # Existing open card: change eligibility after creation and deliver a real
    # pointer short-click. The native callback must recheck it before saving.
    b = drawer.b
    original_sector = b.sector()
    for addr, value in ((0x20000be3, 0), (0x20000be3, 2), (0x200000bc, 6), (0x20000af9, 2)):
        original = b.get(addr)
        b.put(addr, value)
        saves, labels = press(drawer)
        assert not saves and not labels and b.get(LIVE) == 0 and not b.ops
        b.put(addr, original)
    assert b.sector() == original_sector
    print('PASS camera, receiver, unsupported mount and mode reject native short-click', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, default=HERE / 'candidate/iT32_V1.18.bin')
    if not __debug__:
        parser.error('run without optimization to enable regression assertions')
    run(parser.parse_args().image)
