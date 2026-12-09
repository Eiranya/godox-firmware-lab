"""Add preset entry to a pinned manual-wake image. Caller owns the final MD5."""
from hashlib import sha256
from pathlib import Path
from struct import unpack_from
from subprocess import run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASELINE = ROOT / 'it32-auto-off/manual-wake/candidate/iT32_V1.18.bin'
PIN = 'f4eb6127f04585160cf52db9c3c8a8a791489bd082c501519fa82400400c9e4a'
BASE, START, LIMIT = 0x0800c000, 0x0808fd00, 0x08090000
ZIG = ROOT.parent / '2026-12-08/gen/work/toolchain/ziglang/zig'
SITES = {
    'shortcut_site': (0x08015d32, '7c4c2078'),
    'caption_site': (0x08016336, '34f029fc'),
    'key_sample_site': (0x0801e120, 'b64fb74d'),
    'encoder_site': (0x0808bd3a, '2de9f043'),
}
TARGETS = dict(click_return=0x08015d26, caption_return=0x0801633a,
               key_resume=0x0801e124, encoder_resume=0x0808bd3e,
               set_font=0x0804ff04, set_label=0x0804ab8c,
               show_lock=0x08036650, obj_valid=0x0804e4b4,
               obj_del=0x0804c1f8, activity=0x0802ede8)
# Restore the four displaced nonmaster-Step instructions, preserving master Link.
STATIC = (
    # Swap the native card coordinates, retaining each object and action.
    (0x080162de, "0023a522", "f3230a22"),
    (0x08016342, "f3230a22", "0023a522"),
    # Register native encoder group in the same visual order (row-major).
    (0x0803e0dc,
     "696d20680af026f9696920680af022f9d5f8b41020680af01df9d5f8d41020680af018f9d5f8f41020680af013f9d5f8941020680af00ef9696f2068",
     "d5f8941020680af025f9696920680af021f9d5f8b41020680af01cf9d5f8d41020680af017f9d5f8f41020680af012f9696d20680af00ef9696f2068"),
    (0x0803b2f0, '002808bf0024', '012400bf00bf'),  # active preset caption color
    (0x080a3ec8, 'e9f79abe', '20462621'),
    (0x080ab0fc, 'e2f7b0fd', 'fdf729ff'),
    (0x080a7e0c, 'e5f716ff', 'fff739ff'),
    (0x080a7edc, 'e5f7c0fe', 'fbf7f5fd'),
    (0x080a005c, '2de9f041', '704700bf'),  # retire strip setup before allocation
)


def apply(image, page_open, *, zig=ZIG):
    """Apply atomically to a bytearray. Return {flash_address: changed_size}.

    page_open is the linked C function address (either Thumb symbol convention).
    Other modules may already be applied to non-overlapping regions of image.
    """
    parent = BASELINE.read_bytes()
    if sha256(parent).hexdigest() != PIN or len(image) != len(parent):
        raise ValueError('incorrect manual-wake baseline or package size')
    if not isinstance(image, bytearray):
        raise TypeError('expected bytearray')
    if not BASE <= page_open < BASE + 0xa0000:
        raise ValueError('page_open must point into the main MCU application')
    sections = {name: addr for name, (addr, _) in SITES.items()} | {'preset_entry': START}
    extras = {'preset_entry': 'KEEP(*(.preset_entry_font))'}
    layout = 'SECTIONS {\n' + ''.join(f'.{n} {a:#x} : {{ KEEP(*(.{n})) {extras.get(n, "")} }}\n'
        for n, a in sorted(sections.items(), key=lambda item: item[1]))
    layout += '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.note*) }\n}\n'
    layout += ''.join(f'{n} = {a|1:#x};\n' for n,a in (TARGETS | {'page_open':page_open}).items())
    with TemporaryDirectory() as temp:
        path = Path(temp)
        ld = path/'entry.ld'
        elf = path/'entry.elf'
        ld.write_text(layout)
        run([zig,'cc','-target','thumb-freestanding-eabi','-mcpu=cortex_m4','-nostdlib',
             f'-Wl,-T,{ld}', '-Wl,-e,0x0808fd00', HERE/'entry.S',HERE/'caption_font.S','-o',elf],check=True)
        blob = elf.read_bytes()
    edits = {a:(bytes.fromhex(old),bytes.fromhex(new)) for a,old,new in STATIC}
    expected = {a:bytes.fromhex(old) for a,old in SITES.values()}
    shoff, = unpack_from('<I',blob,32)
    stride, count = unpack_from('<HH',blob,46)
    seen = set()
    for i in range(count):
        _, kind, flags, a, pos, size, *_ = unpack_from('<10I',blob,shoff+i*stride)
        if not (flags & 2 and size):
            continue
        if kind != 1 or flags & 1 or a not in sections.values() or a in seen:
            raise ValueError(f'unexpected allocated ELF section at {a:#x}')
        if a == START and size > LIMIT - START:
            raise ValueError('preset entry exceeds its flash reservation')
        edits[a] = (expected.get(a,b'\xff'*size),blob[pos:pos+size])
        seen.add(a)
    if seen != set(sections.values()):
        raise ValueError('missing allocated section')
    for a,(old,new) in edits.items():
        region = slice(a-BASE,a-BASE+len(old))
        if len(old) != len(new) or parent[region] != old or image[region] != old:
            raise ValueError(f'entry preimage mismatch at {a:#010x}')
    for a,(_,new) in edits.items():
        image[a-BASE:a-BASE+len(new)] = new
    return {a:len(new) for a,(_,new) in edits.items()}
