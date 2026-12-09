"""Clear the queued panel notification when committing the independent LCD timeout."""
from hashlib import md5, sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / 'releases/iT32-V1.18-造型灯手势与待机修复-20261209/iT32_V1.18.bin'
PIN = '975156c1239435c35c649532cd3427c63996a7275cc7832a38dc08911ac8801d'
OUTPUT = HERE / 'candidate/iT32_V1.18.bin'
BODY = 0xe1000


def build():
    data = bytearray(BASE.read_bytes())
    assert sha256(data).hexdigest() == PIN
    assert md5(data[:BODY]).digest() == data[BODY:BODY+16]
    offset = 0x0800d370 - 0x0800c000
    assert data[offset:offset+4] == bytes.fromhex('7e f0 bb bc')
    # D36E already read the flag snapshot. BIC.W r1,r1,#0x60 (no NZCV
    # update) falls through to the original STRB. It consumes both old wake
    # flags, as the preceding release already did on its LINK pages.
    data[offset:offset+4] = bytes.fromhex('21 f0 60 01')
    data[BODY:BODY+16] = md5(data[:BODY]).digest()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(data)
    print(sha256(data).hexdigest(), OUTPUT.name)


if __name__ == '__main__':
    build()
