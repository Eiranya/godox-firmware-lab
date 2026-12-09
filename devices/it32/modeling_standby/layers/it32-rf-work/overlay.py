"""iT32 RF layer for ce337c5d. apply() changes only the application bytes."""
import argparse
from hashlib import md5, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE = 0x0800C000
BODY = 0xE1000
SIZE = BODY + 40
BASE_SHA256 = "ce337c5dcf193bffb5cebb07eebff469286819a96628b083ba1006f29f57d192"

# Tuples of flash address, expected instruction bytes, assembled replacement.
# The two literal pools and both native timer expiry bodies stay in place.
_R4 = ("601cc4b2", "14f10104")
_HEX = (
    (0x08026F94, "70b52a49087e10b10a78032a02d00020087670bd401e10f0ff00087618bf70bd",
                 "2a49087e10b90020087670470a78032af9d10138087602d070470000000070b5"),
    (0x080274E4, *_R4),
    (0x08027516, "012900f0db80022900f0e98000f0f7b8", "29b1012900f0da80022900f0e880f6e0"),
    (0x080275CC, "401cc0b2", "10f10100"),
    (0x0802765C, *_R4),
    (0x08027714, *_R4),
    (0x08031814, "70b52449487e10b10a78042a02d00020487670bd401e10f0ff00487618bf70bd",
                 "2449487e10b90020487670470a78042af9d10138487602d070470000000070b5"),
)
PATCHES = tuple((address, bytes.fromhex(old), bytes.fromhex(new)) for address, old, new in _HEX)


def apply(image: bytearray) -> None:
    """Apply one layer to a fresh copy of the exact baseline, before package MD5."""
    if not isinstance(image, bytearray):
        raise TypeError("apply requires bytearray")
    if len(image) != SIZE or sha256(image).hexdigest() != BASE_SHA256:
        raise ValueError(f"expected original iT32 package SHA-256 {BASE_SHA256}")
    for address, old, new in PATCHES:
        offset = address - BASE
        if len(old) != len(new) or image[offset:offset + len(old)] != old:
            raise ValueError(f"incorrect instruction preimage at {address:#010x}")
    for address, old, new in PATCHES:
        offset = address - BASE
        image[offset:offset + len(old)] = new


def seal(image: bytearray) -> None:
    image[BODY:BODY + 16] = md5(memoryview(image)[:BODY]).digest()


def control_for(candidate: bytes) -> bytes:
    """Make an in-memory A/B control for a sealed single-layer or merged BIN."""
    if len(candidate) != SIZE or md5(candidate[:BODY]).digest() != candidate[BODY:BODY + 16]:
        raise ValueError("invalid candidate length or body MD5")
    control = bytearray(candidate)
    for address, old, new in PATCHES:
        offset = address - BASE
        if candidate[offset:offset + len(new)] != new:
            raise ValueError(f"candidate lacks the complete RF layer at {address:#010x}")
        control[offset:offset + len(new)] = old
    seal(control)
    return bytes(control)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path, help="output BIN path")
    args = parser.parse_args()
    if args.baseline.resolve() == args.output.resolve() or (
        args.output.exists() and args.output.samefile(args.baseline)
    ):
        parser.error("output must be separate from the baseline")
    image = bytearray(args.baseline.read_bytes())
    apply(image)
    seal(image)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as temp:
        path = Path(temp.name)
        try:
            temp.write(image)
            temp.close()
            path.replace(args.output)
        finally:
            if path.exists():
                path.unlink()
    print(sha256(image).hexdigest(), args.output)


if __name__ == "__main__":
    main()
