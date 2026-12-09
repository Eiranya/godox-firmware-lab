"""Rebuild the three UI sections from C and the audited, fixed-address ABI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2] / "2026-12-08/gen/work"
SLOTS = {".model": (0x0808c038, 0x0808c826),
         ".tile": (0x0808c86a, 0x0808c8fa),
         ".grid": (0x0808e800, 0x0808efa0)}


def read_elf(raw):
    offset, = struct.unpack_from("<I", raw, 32)
    stride, count, names = struct.unpack_from("<HHH", raw, 46)
    headers = [struct.unpack_from("<10I", raw, offset + i*stride) for i in range(count)]
    def string(section, index):
        start = section[4] + index
        return raw[start:raw.index(0, start)].decode()
    allocated = {}
    symbols = {}
    for h in headers:
        if h[2] & 2 and h[5]:
            name = string(headers[names], h[0])
            if name not in SLOTS or h[1] != 1 or h[2] & 1:
                raise ValueError(f"unexpected allocated section {name}")
            lo, hi = SLOTS[name]
            if h[3] != lo or h[3] + h[5] > hi:
                raise ValueError(f"section outside UI allocation: {name}")
            allocated[name] = raw[h[4]:h[4]+h[5]]
        if h[1] == 2:
            for p in range(h[4], h[4] + h[5], h[9]):
                index, value, size, info = struct.unpack_from("<IIIB", raw, p)
                if (info & 15) == 2 and size:
                    symbols[string(headers[h[6]], index)] = value & ~1
    if set(allocated) != set(SLOTS):
        raise ValueError("missing UI sections")
    return allocated, symbols


def build(zig, out):
    out.mkdir(parents=True, exist_ok=True)
    src = HERE / "src"
    with TemporaryDirectory(dir=out) as folder:
        tmp = Path(folder)
        env = dict(os.environ, TMPDIR=str(tmp), ZIG_GLOBAL_CACHE_DIR=str(tmp/"global"),
                   ZIG_LOCAL_CACHE_DIR=str(tmp/"local"), CLANG_MODULE_CACHE_PATH=str(tmp/"modules"))
        cc = [str(zig), "cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4+no_movt",
              "-Oz", "-mllvm", "-enable-machine-outliner=always",
              "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
              "-ffunction-sections", "-fdata-sections", "-fno-unwind-tables",
              "-fno-asynchronous-unwind-tables", "-nostdlib"]
        objects = []
        for stem in ("model_draw", "paint", "grid"):
            obj = tmp / (stem + ".o")
            subprocess.run([*cc, "-c", src/(stem + ".c"), "-o", obj], cwd=tmp, env=env, check=True)
            objects.append(obj)
        elf = tmp/"ui.elf"
        subprocess.run([zig, "ld.lld", *objects, "-T", src/"ui.ld", "--emit-relocs",
                        "-Map=" + str(out/"ui.map"), "-o", elf], cwd=tmp, env=env, check=True)
        sections, symbols = read_elf(elf.read_bytes())
        payload = b"".join(sections[name] for name in SLOTS)
        (out/"ui.bin").write_bytes(payload)
        layout = {"sha256": hashlib.sha256(payload).hexdigest(),
                  "sizes": [len(sections[name]) for name in SLOTS],
                  "wheel": [symbols["prev"], symbols["next"]]}
        (out/"ui.json").write_text(json.dumps(layout, indent=2) + "\n")
        elf.replace(out/"ui.elf")
        for name, (start, _) in SLOTS.items():
            print(f"{name} {start:#010x} + {len(sections[name])} B")
        print("wheel targets", *(hex(symbols[key]) for key in ("prev", "next")))
        print("SHA256", hashlib.sha256(payload).hexdigest())
    return payload


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--zig", type=Path, default=WORK/"toolchain/ziglang/zig")
    p.add_argument("--out", type=Path, default=HERE/".build")
    args = p.parse_args()
    data = build(args.zig.resolve(), args.out.resolve())
    for name in ("ui.bin", "ui.json"):
        reference = HERE/name
        if reference.is_file() and reference.read_bytes() != (args.out/name).read_bytes():
            raise SystemExit(f"link differs from delivered {name}")
