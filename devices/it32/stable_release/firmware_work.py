from pathlib import Path
import hashlib
import struct

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB

ROOT = Path(__file__).resolve().parent
SPECS = {
    "iT32": (0x0800C000, 0x90274, "34667d1b2b9dabad7b368cd8c711ad56520b327eddf34e76273cef9985705dc2"),
}
DIS = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
ASM = Ks(KS_ARCH_ARM, KS_MODE_THUMB)


class Image:
    def __init__(self, model):
        self.model = model
        self.base, self.free, expected = SPECS[model]
        self.original = (ROOT / (model + ".bin")).read_bytes()
        assert hashlib.sha256(self.original).hexdigest() == expected
        self.data = bytearray(self.original)
        self.changes = []

    def change(self, at, data, desc):
        old = self.data[at:at+len(data)]
        assert old != data, (self.model, hex(at), desc)
        self.data[at:at+len(data)] = data
        self.changes.append([hex(at), old.hex(), bytes(data).hex(), desc])

    def instruction(self, at):
        return next(DIS.disasm(self.data[at:at+4], self.base + at, 1))

    def imm(self, old, new, offsets, desc):
        for at in offsets:
            i = self.instruction(at)
            assert "#" + hex(old) in i.op_str, (self.model,hex(at),i.mnemonic,i.op_str,old)
            b = bytearray(i.bytes)
            k = 0 if i.size == 2 else 2
            assert b[k] == old, (self.model,hex(at),b.hex(),old)
            b[k] = new
            j = next(DIS.disasm(b, self.base + at, 1))
            assert j.mnemonic == i.mnemonic and j.op_str == i.op_str.replace("#" + hex(old), "#" + hex(new)), (i.op_str,j.op_str)
            self.change(at,b,desc)

    def assemble(self, at, source):
        return bytes(ASM.asm(source, self.base + at)[0])

    def reserve(self, payload, desc):
        at = self.free
        assert at+len(payload) <= 0xa0000
        assert self.data[at:at+len(payload)] == b"\xff"*len(payload)
        self.change(at,payload,desc)
        self.free = (at+len(payload)+3)&~3
        return at

    def inject(self, source, desc):
        return self.reserve(self.assemble(self.free,source),desc)

    def jump(self, at, dest, desc):
        code = self.assemble(at,f"b.w {self.base+dest}")
        assert len(code)==4
        i = next(DIS.disasm(code,self.base+at,1))
        assert int(i.op_str[1:],16)==self.base+dest
        self.change(at,code,desc)

    def addr(self, offset):
        return hex(self.base + offset)

    def ptr(self, offset, new, desc):
        self.change(offset,struct.pack("<I",self.base+new),desc)


def build_it32():
    img=Image("iT32")
    img.imm(70,90,[
        0x14028,0x14030,0x1ADC4,0x1ADCC,0x1ADD6,0x1ADE2,
        0x17B4E,0x17B52,0x17B66,0x22694,0x2269C,0x226B6,
        0x8A80,0x8A84,0x8A9A,0x8A9E,0x119D2,0x119D6,0x119E6,
        0x11A04,0x11A08,0x23AC2,0x23AC6,
    ],"Manual UI/settings and wireless power ceiling")
    img.imm(51,71,[0x17B62],"Persistent strobe-group power range")
    img.imm(70,90,[0x18D70,0x18D82,0x1988C,0x1989C,0x19998,0x199A0,0x199C6,0x199D6,0x199D8,0x19AB0,0x1A4F8,0x1A5B0,0x1A5B4,0x1A5CA,0x1A5CE,0x1A5D0,0x1A7CE,0x1AE80,0x1AEBA,0x1EBA4,0x1EC5C,0x1EC60,0x1EC76,0x1EC7A,0x1EC7C,0x1EE7A],"iT32 manual power controls")
    img.imm(71,91,[0x1A59C,0x1EC48],"iT32 inclusive slider length")
    lower_table(img,0x080628C0,81,[0x1E18,0xB86C,0xCE40,0xCE80,0x12B64,0x155F0,0x15F4C,0x1BA70],rows=2,stride=96)
    lower_table(img,0x08062B98,81,[0x2058,0xBB34,0xCDA8,0x12DAC,0x157DC,0x161E8,0x1BD7C],packed=True)
    for first,second,s,d,t in [
        (0x1CC2,0x1CC6,"r0","r0","r4"),(0xB600,0xB60A,"r2","r2","sl"),
        (0xCE1A,0xCE1E,"r0","r0","r2"),(0xCE5A,0xCE5E,"r0","r0","r2"),
        (0x12980,0x1298A,"r2","r2","sl"), (0x154A6,0x154AC,"r0","r0","ip"),
        (0x15D2C,0x15D36,"r2","r2","sl"), (0x1B7B6,0x1B7C0,"r2","r2","sl"),
    ]:
        change_stride(img,s,d,t,first,second)
    img.imm(80,90,[
        0x1CD8,0x1DE4,0x1FBC,0xB606,0xB840,0xBA96,
        0xCD80,0xCE0E,0xCE4E,0x12986,0x12B3A,0x12D18,
        0x154BC,0x155D6,0x15742,0x15D32,0x15F22,0x1614A,
        0x1B7BC,0x1BA48,0x1BCDE,
    ],"Index extended iT32 flash timing tables")
    new_power_step(img,0x22504,0x22676,70)
    install_nikon_d_group(img)
    return img


new_power_step = lower_table = change_stride = install_nikon_d_group = None
