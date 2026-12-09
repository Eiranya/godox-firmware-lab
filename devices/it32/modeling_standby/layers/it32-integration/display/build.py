"""Rebuild the position-dependent Thumb code with Zig and extract its text."""
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

def assemble(zig):
    with tempfile.TemporaryDirectory() as tmp:
        elf = Path(tmp) / 'display.elf'
        env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=tmp+'/global', ZIG_LOCAL_CACHE_DIR=tmp+'/local')
        subprocess.run([zig, 'cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_m4',
                        '-nostdlib', '-Wl,-T,display.ld', '-Wl,-e,screen_multiplier',
                        'multiplier.S', '-o', elf], cwd=HERE, env=env, check=True)
        data = elf.read_bytes()
        offset, = struct.unpack_from('<I', data, 32)
        stride, count = struct.unpack_from('<HH', data, 46)
        sections = [struct.unpack_from('<10I', data, offset+i*stride) for i in range(count)]
        section, = [s for s in sections if s[2] & 2 and s[5]]
        assert section[3] == 0x080a8c58 and section[5] <= 0x86
        return data[section[4]:section[4]+section[5]]

if __name__ == '__main__':
    (HERE/'multiplier.bin').write_bytes(assemble(Path(sys.argv[1]).resolve()))
