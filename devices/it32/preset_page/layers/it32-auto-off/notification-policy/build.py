"""Apply the display policy before RF status producers share the alarm/input flags."""
from hashlib import md5, sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / 'drawer-touch/candidate/iT32_V1.18.bin'
OUTPUT = HERE / 'candidate/iT32_V1.18.bin'
PIN = '9f288e38914f3b227e3f72c2e2cc44832e5ff5c0d27da73de4ad60455b3b0fa7'
BASE, BODY = 0x0800c000, 0xe1000

# RF data/dirty flags are already committed before each of the three branches.
# Status changes alone have no authority to alter panel or idle state. Do not
# consume pending requests from other producers, even at the LCD timeout edge.
PATCHES = (
    (0x0801ffa0, '0e f0 22 ff', '04 e0 00 bf'),  # skip activity + enqueue; still drain existing queue
    (0x08029df2, '36 d0', '36 e0'),             # group update -> normal epilogue
    (0x08029ea8, '0c d0', '0c e0'),             # group update -> commit remaining fields
    (0x0800d370, '21 f0 60 01', '21 f0 20 01'), # preserve pending IRQ/safety notification
)

def build():
    parent = PARENT.read_bytes()
    assert sha256(parent).hexdigest() == PIN and md5(parent[:BODY]).digest() == parent[BODY:BODY+16]
    image = bytearray(parent)
    for address, expected, replacement in PATCHES:
        start = address - BASE
        old, new = bytes.fromhex(expected), bytes.fromhex(replacement)
        assert len(old) == len(new) and image[start:start+len(old)] == old
        image[start:start+len(old)] = new
    assert image[0xa0000:] == parent[0xa0000:]
    image[BODY:BODY+16] = md5(image[:BODY]).digest()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(image)
    print(sha256(image).hexdigest(), OUTPUT)

if __name__ == '__main__':
    build()
