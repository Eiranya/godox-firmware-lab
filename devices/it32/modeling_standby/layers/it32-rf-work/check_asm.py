"""Reassemble rf.S and compare its installed sections with all seven overlay writes."""
import argparse
import os
from pathlib import Path
from struct import unpack_from
import subprocess
from tempfile import TemporaryDirectory

from overlay import PATCHES

HERE = Path(__file__).resolve().parent
SECTIONS = {0x08026F94: "tx_timer", 0x080274E4: "advance_r4", 0x08027516: "power_dispatch",
            0x080275CC: "advance_r0", 0x0802765C: "advance_r4", 0x08027714: "advance_r4",
            0x08031814: "rx_timer"}


def verify(obj):
    assert obj[:6] == b"\x7fELF\x01\x01" and unpack_from("<H", obj, 18)[0] == 40
    table, = unpack_from("<I", obj, 32)
    stride, count, strings = unpack_from("<3H", obj, 46)
    sections = [unpack_from("<10I", obj, table + n*stride) for n in range(count)]
    start, size = sections[strings][4:6]
    names = obj[start:start+size]
    code = {}
    for i, section in enumerate(sections):
        name = names[section[0]:].split(b"\0", 1)[0].decode()
        if name.startswith(".rf."):
            assert not any(s[1] in (4, 9) and s[7] == i for s in sections), name
            start, size = section[4:6]
            code[name[4:]] = obj[start:start+size]
    assert set(code) == set(SECTIONS.values()) and set(SECTIONS) == {a for a, _, _ in PATCHES}
    for address, _, replacement in PATCHES:
        name = SECTIONS[address]
        area = code[name]
        if name == 'power_dispatch':
            assert len(area) == 0x08027714 - address and not any(area[len(replacement):])
            area = area[:len(replacement)]
        assert area == replacement, hex(address)
        print(f"{address:08x}  {len(area):2d} B  {area.hex()}  {name}")


def main():
    if not __debug__:
        raise SystemExit("run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zig", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(dir=HERE) as tmp:
        obj = Path(tmp) / 'rf.o'
        env = dict(os.environ, TMPDIR=tmp, ZIG_GLOBAL_CACHE_DIR=tmp+'/global',
                   ZIG_LOCAL_CACHE_DIR=tmp+'/local', CLANG_MODULE_CACHE_PATH=tmp+'/modules')
        subprocess.run([args.zig.resolve(), 'cc', '-target', 'thumb-freestanding-eabi',
                        '-mcpu=cortex_m4', '-c', HERE / 'rf.S', '-o', obj], env=env, check=True)
        verify(obj.read_bytes())
    print("PASS source matches standalone overlay")


if __name__ == '__main__':
    main()
