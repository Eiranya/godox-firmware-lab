"""Install scene11 clip culling on ce337 UI slots or upgrade the compact UI layer."""
import argparse
from hashlib import md5, sha256
import os
import json
from pathlib import Path
from struct import pack
from tempfile import NamedTemporaryFile

BASE = 0x0800c000
BODY = 0xe1000
SIZE = BODY + 40
BASELINE = "ce337c5dcf193bffb5cebb07eebff469286819a96628b083ba1006f29f57d192"
FOOTER = bytes.fromhex("695433325f56312e31382e62696e0e00aa55669977882233")
PAYLOAD = Path(__file__).with_name("ui.bin")
LAYOUT = json.loads(PAYLOAD.with_suffix(".json").read_text())
PAYLOAD_SHA = LAYOUT["sha256"]
# (address, old end exclusive, linked bytes, original entire-function hash)
SLOTS = (
    (0x0808c038, 0x0808c826, LAYOUT["sizes"][0], "1737486586be0c9191f0fa44b98268d88edd0f2b97f75e2010c08d8e39b702e6"),
    (0x0808c86a, 0x0808c8fa, LAYOUT["sizes"][1], "e10413ff5dd21daeb604bf32337a64e98ea264baf86f22c45f0c442307a11018"),
    (0x0808e800, 0x0808efa0, LAYOUT["sizes"][2], "ef83ba18437ca82f74e066ba7baafd04d39e5e04b68d8946f31308214611c44e"),
)
# Hash only the old layer's *live* bytes. Its released tails may already
# belong to someone else. These values also allow upgrading without old ui.bin.
PREVIOUS = (
    (2024, "ac082145f57ee0d3aa72bf1ba387244503365797014e22f78690ee21dc0bbece"),
    (144,  "fce66ceeb2f8100e1b2ca8b2f95cdea4edc011591f8d15c264a4a627b9b55661"),
    (1160, "0320d7d0254052754c98fc0796a01087d5cd8e6ffd59bb1bd526cad6f4f44777"),
)
FREED = tuple((start+n, end) for start, end, n, _ in SLOTS if start+n < end)
TAIL_END = 0x08097858
# Identical address-sensitive UI dependencies, including the native installation hook.
ABI = (
    (0x0808c826, 0x0808c86a, "aa8559e5ff523b8d0a4525146639aeb5e2a6b494d0a7cf0a22c65e757fb7e90c"),
    (0x0808c8fa, 0x0808c95a, "58515934b2251f6049f44eb6e644d42df7825232bef1bce75f6004cc426640ca"),
    (0x0808b88c, 0x0808b93c, "5f87b82b614d0d35245b296623662f6f596295de1d8a0bbcb81456fa5423a529"),
    (0x0808cbe2, 0x0808cc00, "9161144ed668665d83ee63307beb17dad9c6f2af9288cafdf0c127ff051e9343"),
    (0x080a70ac, 0x080a70f0, "ec9fa1b064a8012bd29a987ca46505a0e21ffc5017c237e4318eacb6ec20c3a8"),
    (0x080abb60, 0x080abb82, "453691d21ea91414f3f57f3f3f4be619e28a0be12fc70f2f3bda291c028f09f3"),
)


def _bl(site, target):
    displacement = target - site - 4
    if displacement & 1 or not -(1 << 24) <= displacement < (1 << 24):
        raise ValueError("unreachable Thumb BL")
    sign = (displacement >> 24) & 1
    j1 = 1 ^ sign ^ ((displacement >> 23) & 1)
    j2 = 1 ^ sign ^ ((displacement >> 22) & 1)
    return pack("<HH", 0xf000 | sign << 10 | ((displacement >> 12) & 1023),
                0xd000 | j1 << 13 | j2 << 11 | ((displacement >> 1) & 2047))


HOOKS = (
    (0x0803f448, bytes.fromhex("4ff01afc"), _bl(0x0803f448, LAYOUT["wheel"][0])),
    (0x0803f472, bytes.fromhex("4ff06dfc"), _bl(0x0803f472, LAYOUT["wheel"][1])),
)
PREVIOUS_WHEEL = (0x0808ea40, 0x0808eaf4)


def live_parts():
    if any(n <= 0 or start+n > end for start,end,n,_ in SLOTS):
        raise ValueError("section would leave the UI allocation")
    if any(t & 1 or not SLOTS[2][0] <= t < SLOTS[2][0]+SLOTS[2][2] for t in LAYOUT["wheel"]):
        raise ValueError("wheel target outside live UI")
    data = PAYLOAD.read_bytes()
    if sha256(data).hexdigest() != PAYLOAD_SHA or len(data) != sum(s[2] for s in SLOTS):
        raise ValueError("incorrect ui.bin")
    offset = 0
    for start, _, size, _ in SLOTS:
        yield start, data[offset:offset+size]
        offset += size
    for start, _, replacement in HOOKS:
        yield start, replacement


def _check_abi(image):
    if len(image) != SIZE or image[BODY+16:] != FOOTER:
        raise ValueError("expected an iT32 V1.18 package")
    if image[0x0805a6a2-BASE:0x0805a6a6-BASE] != bytes.fromhex("34f0adb8"):
        raise ValueError("unexpected Multi popup install hook")
    for start, end, digest in ABI:
        if sha256(image[start-BASE:end-BASE]).hexdigest() != digest:
            raise ValueError(f"incompatible UI dependency at {start:#010x}")
    for name, lo, hi, digest in json.loads(PAYLOAD.with_name("render_abi.json").read_text()):
        if sha256(image[lo-BASE:hi-BASE]).hexdigest() != digest:
            raise ValueError(f"incompatible renderer/geometry: {name} at {lo:#010x}")


def check_installed(image):
    """Verify live UI bytes on a merged image, including a reused free tail."""
    _check_abi(image)
    for addr, data in live_parts():
        if image[addr-BASE:addr-BASE+len(data)] != data:
            raise ValueError(f"UI layer missing or modified at {addr:#010x}")


def apply(image: bytearray) -> None:
    """Preflight all edits, install in place, leave container MD5 to the caller."""
    if not isinstance(image, bytearray):
        raise TypeError("apply requires bytearray")
    _check_abi(image)
    parts = list(live_parts())
    if all(image[a-BASE:a-BASE+len(b)] == b for a, b in parts):
        return
    stock = all(sha256(image[a-BASE:b-BASE]).hexdigest() == digest for a,b,_,digest in SLOTS)
    erase = []
    for (start,end,new_size,_), (old_size,old_digest) in zip(SLOTS, PREVIOUS):
        if stock:
            old_size = end-start
        else:
            offset = start-BASE
            if sha256(image[offset:offset+old_size]).hexdigest() != old_digest:
                raise ValueError(f"UI slot conflict at {start:#010x}")
            if new_size > old_size and image[offset+old_size:offset+new_size] != b"\xff"*(new_size-old_size):
                raise ValueError(f"previously released UI space now occupied at {start+old_size:#010x}")
        if old_size > new_size:
            erase.append((start+new_size,start+old_size))
    for (addr, expected, _),old_target in zip(HOOKS,PREVIOUS_WHEEL):
        if not stock:
            expected = _bl(addr,old_target)
        if image[addr-BASE:addr-BASE+4] != expected:
            raise ValueError(f"wheel hook conflict at {addr:#010x}")
    for addr, data in parts:
        image[addr-BASE:addr-BASE+len(data)] = data
    for start, end in erase:
        image[start-BASE:end-BASE] = b"\xff" * (end-start)


def seal(image):
    image[BODY:BODY+16] = md5(image[:BODY]).digest()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--expect-input-sha256", help="optionally pin a particular sealed input")
    args = cli.parse_args()
    image = bytearray(args.baseline.read_bytes())
    source_sha = sha256(image).hexdigest()
    if md5(image[:BODY]).digest() != image[BODY:BODY+16]:
        cli.error("incorrect input package MD5")
    if args.expect_input_sha256 and source_sha != args.expect_input_sha256:
        cli.error("incorrect input SHA-256")
    if args.baseline.resolve() == args.output.resolve():
        cli.error("choose a separate output path")
    apply(image)
    seal(image)
    check_installed(image)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(image)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            name.replace(args.output)
        finally:
            name.unlink(missing_ok=True)
    print(f"input  {source_sha}  {args.baseline}")
    print(f"output {sha256(image).hexdigest()}  {args.output}")


if __name__ == "__main__":
    main()
