"""Guard the EXTI4 activity handoff using the current acquisition's decoded-contact flag."""
from hashlib import md5, sha256
from pathlib import Path
from struct import pack

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / 'timeout-relight/candidate/iT32_V1.18.bin'
OUTPUT = HERE / 'candidate/iT32_V1.18.bin'
PIN = '19703c73530aba7dfe0b53cfccefefcf7aa8240f3c43ec715d39167743e7f2ce'
BASE, BODY = 0x0800c000, 0xe1000
SITE, GUARD = 0x08016a7a, 0x0808fba8


def branch(site, target, link=False):
    delta = target - site - 4
    assert delta % 2 == 0 and -(1 << 24) <= delta < (1 << 24)
    sign = (delta >> 24) & 1
    j1 = 1 ^ sign ^ ((delta >> 23) & 1)
    j2 = 1 ^ sign ^ ((delta >> 22) & 1)
    return pack('<HH', 0xf000 | sign << 10 | (delta >> 12 & 1023),
                (0xd000 if link else 0x9000) | j1 << 13 | j2 << 11 | (delta >> 1 & 2047))


def build():
    data = bytearray(PARENT.read_bytes())
    assert sha256(data).hexdigest() == PIN and md5(data[:BODY]).digest() == data[BODY:BODY+16]
    # The parser clears +0x75 before reading the bus. It sets it only on a decoded
    # contact. Preserve its cached press for the normal release timeout after one bad read.
    code = (branch(GUARD, 0x0803089c, True)
            + bytes.fromhex('03 48 00 78 08 b1')  # ldr r0, literal at +20; ldrb; cbz +14
            + branch(GUARD+10, SITE+4)
            + branch(GUARD+14, 0x08016ac2)       # acknowledge EXTI4
            + bytes.fromhex('00 bf') + pack('<I', 0x20001338+0x75))
    # CBZ at +8 uses PC=+12, imm=2, target=+14.
    assert len(code) == 24 and GUARD+len(code) == 0x0808fbc0
    for addr, old, new in ((SITE, branch(SITE, 0x0803089c, True), branch(SITE, GUARD)),
                           (GUARD, b'\xff'*len(code), code)):
        offset = addr-BASE
        assert data[offset:offset+len(old)] == old
        data[offset:offset+len(old)] = new
    data[BODY:BODY+16] = md5(data[:BODY]).digest()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(data)
    print(sha256(data).hexdigest())


if __name__ == '__main__':
    build()
