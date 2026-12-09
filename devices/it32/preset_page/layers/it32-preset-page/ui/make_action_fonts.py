"""Regenerate the two small 1-bpp Unifont 16.0.04 subsets from unifont.hex.gz."""
import gzip
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]

def face(source, text, size, name, section):
    codes = sorted(set(map(ord, text)))
    rows = ['.syntax unified', f'.section {section},"a",%progbits', '.balign 4',
            f'.global {name}', f'{name}:', '.word 0x08047a95,0x08047999',
            f'.short {size+4},2', '.word 0x1fe00,face_info,0,0', 'face_info:',
            '.word pixels,metrics,cmap,0', '.short 0,0x201', '.word 0', 'cmap:',
            f'.word {codes[0]}', f'.short {codes[-1]-codes[0]+1},1', '.word offsets,0',
            f'.short {len(codes)}', '.byte 3,0', 'offsets:',
            '.short '+','.join(str(c-codes[0]) for c in codes), '.balign 4', 'metrics:', '.space 16']
    pixels = bytearray()
    for code in codes:
        glyph = source[code]
        assert len(glyph) == 32
        bits = ''.join(f'{v:08b}' for v in glyph)
        scaled = ''.join(bits[16*((2*y+1)*16//(2*size)) + (2*x+1)*16//(2*size)] for y in range(size) for x in range(size))
        scaled += '0' * (-len(scaled) % 8)
        rows += [f'.word {len(pixels)},{(size+1)*16}', f'.short {size},{size},0,0']
        pixels.extend(int(scaled[i:i+8],2) for i in range(0,len(scaled),8))
    rows += ['pixels:'] + ['.byte '+','.join(map(str,pixels[i:i+16])) for i in range(0,len(pixels),16)]
    return '\n'.join(rows)+'\n'

if __name__ == '__main__':
    with gzip.open(sys.argv[1],'rt') as f:
        source = {int(code,16):bytes.fromhex(data) for code,data in (line.strip().split(':') for line in f)}
    (ROOT/'ui/action_font.S').write_text(face(source,'应用储存删除清空当前参数',18,'action_font','.rodata.action_font'))
    (ROOT/'entry/caption_font.S').write_text(face(source,'预设',26,'card_font','.preset_entry_font'))
