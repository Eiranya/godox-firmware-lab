"""Generate the small native one-bit face. Inputs: Unifont 16.0.04 HEX.gz and approved HTML."""
import base64, gzip, io, re, sys
from pathlib import Path
from PIL import Image

chars = '已存空槽应用储删除清当前参数功率焦距造型灯取消确认覆盖成功失败'
with gzip.open(sys.argv[1], 'rt') as source:
    glyphs = {int(key,16):(16,16,bytes.fromhex(data)) for key,data in (s.strip().split(':') for s in source) if chr(int(key,16)) in chars}
assert len(glyphs)==len(set(chars))
html=Path(sys.argv[2]).read_text()
for code, cls, size in [(0xe001,'bolt',(12,18)),(0xe002,'bulb',(14,18)),(0xe003,'back-icon',(23,20))]:
    raw=re.search(r'\.'+cls+r' \{--glyph:url\(data:image/png;base64,([^)]*)',html)[1]
    im=Image.open(io.BytesIO(base64.b64decode(raw))).convert('L'); im.thumbnail(size, Image.Resampling.LANCZOS)
    bits=''.join('1' if v>=85 else '0' for v in im.getdata()); bits+='0'*(-len(bits)%8)
    glyphs[code]=(*im.size, bytes.fromhex(f'{int(bits,2):0{len(bits)//4}x}'))
keys=sorted(glyphs)
lines=['.syntax unified','.section .rodata.pfont,"a",%progbits','.balign 4','.global page_font','page_font:','.word 0x08047a95,0x08047999','.short 20,2','.word 0x1fe00,font_info,0,0','font_info:','.word masks,metrics,maps,0','.short 0,0x201','.word 0','maps:',f'.word {keys[0]}',f'.short {keys[-1]-keys[0]+1},1','.word codes,0',f'.short {len(keys)}','.byte 3,0','codes:', '.short '+','.join(str(k-keys[0]) for k in keys),'.balign 4','metrics:', '.space 16']
off=0
for k in keys:
    w,h,raw=glyphs[k]; lines += [f'.word {off},{(w+1)*16}',f'.short {w},{h},0,0']; off+=len(raw)
lines+=['masks:']+['.byte '+','.join(map(str,glyphs[k][2])) for k in keys]
Path(__file__).with_name('font.S').write_text('\n'.join(lines)+'\n')
