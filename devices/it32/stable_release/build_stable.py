from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, is_zipfile

import firmware_work
from build_it32_r3 import build

STOCK_SHA256 = firmware_work.SPECS["iT32"][2]
RELEASE_SHA256 = "9d4f97d13b800c192f454c015ce9a79692b96384ba0a464fdb7ec8d98f4d6fd8"


def read_stock(path):
    if is_zipfile(path):
        with ZipFile(path) as archive:
            for entry in archive.infolist():
                if entry.filename.lower().endswith(".bin"):
                    image = archive.read(entry)
                    if sha256(image).hexdigest() == STOCK_SHA256:
                        return image
    else:
        image = path.read_bytes()
        if sha256(image).hexdigest() == STOCK_SHA256:
            return image
    raise ValueError(f"Expected the original iT32 V1.18 image (SHA-256 {STOCK_SHA256}).")


def build_release(stock):
    saved = {
        name: getattr(firmware_work, name)
        for name in (
            "ROOT", "Image", "new_power_step", "lower_table", "change_stride", "install_nikon_d_group"
        )
    }
    with TemporaryDirectory(prefix="it32-stable-") as directory:
        try:
            firmware_work.ROOT = Path(directory)
            (firmware_work.ROOT / "iT32.bin").write_bytes(stock)
            image = bytes(build(all_mounts=True, presets=True, max_manual_power=100).data)
        finally:
            for name, value in saved.items():
                setattr(firmware_work, name, value)

    if image[0xA0000:0xE1000] != stock[0xA0000:0xE1000]:
        raise ValueError("The embedded X5 images changed.")
    if sha256(image).hexdigest() != RELEASE_SHA256:
        raise ValueError("The build does not match the published iT32 V1.18 stable release.")
    return image


def main():
    parser = ArgumentParser(description="Rebuild the published iT32 V1.18 1/1024 baseline.")
    parser.add_argument("--input", type=Path, required=True, help="Original Godox ZIP or BIN.")
    parser.add_argument("--output", type=Path, required=True, help="Path to a new output BIN.")
    args = parser.parse_args()
    try:
        image = build_release(read_stock(args.input))
        with args.output.open("xb") as output:
            output.write(image)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"SHA-256 {RELEASE_SHA256}")


if __name__ == "__main__":
    main()
