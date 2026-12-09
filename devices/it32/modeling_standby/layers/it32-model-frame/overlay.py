"""iT32 V1.18 scene 11 modeling-light power-row frame. Standalone, stdlib only."""
import argparse
from hashlib import md5, sha256
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

APP, BODY, SIZE = 0x0800c000, 0xe1000, 0xe1028
FOOTER = bytes.fromhex('695433325f56312e31382e62696e0e00aa55669977882233')
PAYLOAD = bytes.fromhex(
    '03f0eabb02f022bf112b16d216484278012a12d1027922b9827972b1427a9a42'
    '0bd11846fff7bcfb29464ff0000c4ff0ff0e10b14ff6e07201e04ff6ff722046'
    'fdf7c0b884420bd0112c09d23978012906d1b978a14203d103b4fbf7e2fc03bc'
    'a0f11701fcf704bce8fc0010')
HUNKS = (
    (0x0808bf38, bytes.fromhex('a0f11701'), PAYLOAD[:4]),
    (0x0808c88c, bytes.fromhex('4ff6ff72'), PAYLOAD[4:8]),
    (0x0808f6d4, b'\xff' * (len(PAYLOAD)-8), PAYLOAD[8:]),
)
# Hash the resident routines we depend on in their pre-overlay form. Leave the
# known gesture table/cases and unrelated insertions available to the integrator.
ABI = (
    (0x0808b0ee, 0x0808b114, 'c0a75843a056573a57fc2ad4d6c6eba9179b9df3b88bf91420aabf0422f41c20'),
    (0x0808b88c, 0x0808bf46, '3543929981bb150356f59ada76a69825442b007c6bdc4dd296ff767d4c396f85'),
    (0x0808bf80, 0x0808c8c4, '3f666cb953a84e6d4f0fc896f32ef5fba885bb9ef2e424bd00af568f46c7c6d9'),
    (0x0808ee6c, 0x0808eed4, '5cf61815a3ff8e68e781e2dad158965716ac92edeb737f3c96f49aad64ee4ced'),
    (0x0808eed4, 0x0808eef4, '8512cfd89c81235f50e8f1d73b1de3a457bb75e36d0df34d8bb12387e7c083af'),
    (APP+0xa0000, APP+BODY, '0338f59847b82f8c8ccbd2b7fce0f28c9fa9e3cdeadc6dba51500db3e9f94a80'),
)


def apply(data):
    """Return a sealed bytes image. Accept bytes or bytearray and allow reapplication."""
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError('expected a bytes or bytearray firmware package')
    if len(data) != SIZE or data[BODY+16:] != FOOTER or md5(data[:BODY]).digest() != data[BODY:BODY+16]:
        raise ValueError('iT32 V1.18 package size, footer or body MD5 mismatch')
    work = bytearray(data)
    installed = []
    for address, before, after in HUNKS:
        region = slice(address-APP, address-APP+len(before))
        actual = data[region]
        if actual != before and actual != after:
            raise ValueError(f'overlay collision at {address:#010x}')
        installed.append(actual == after)
        work[region] = before
    if any(installed) and not all(installed):
        raise ValueError('partially installed frame overlay')
    for start, end, expected in ABI:
        if sha256(work[start-APP:end-APP]).hexdigest() != expected:
            raise ValueError(f'incompatible resident ABI at {start:#010x}')
    for address, _, after in HUNKS:
        work[address-APP:address-APP+len(after)] = after
    work[BODY:BODY+16] = md5(work[:BODY]).digest()
    return bytes(work)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    if args.input.resolve() == args.output.resolve():
        p.error('select a separate output path')
    result = apply(args.input.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as temp:
        tmp_path = Path(temp.name)
        try:
            temp.write(result)
            temp.close()
            os.replace(tmp_path, args.output)
        finally:
            tmp_path.unlink(missing_ok=True)
    print(f'{sha256(result).hexdigest()}  {args.output}')
